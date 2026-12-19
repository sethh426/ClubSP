"""Private workspace integration tests; all property/contact values are synthetic fixtures."""
from datetime import datetime, timedelta, timezone
from tempfile import TemporaryDirectory
import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
from uuid import uuid4

from app.auth import OwnerAuth, SESSION_COOKIE
from app.operations import business_today
from app.port_market import PortMarketBook, market_state, reviewed_contract, amount_cents
from app.port_parcels import PortParcelResearch, LAYER, parcel_query
from app.relationships import RelationshipBook
from app.server import create_server
from app.service import Application


def key():
    return str(uuid4())


class StopRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class PortMarketTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = Application(self.temp.name + "/test.db")
        self.relationships = RelationshipBook(self.app)
        self.book = PortMarketBook(self.app.database)

    def buyer(self):
        profile = self.relationships.save({
            "request_key": key(), "name": "Test Buyer", "company": "Test Company",
            "email": "test@example.test", "kind": "investor", "status": "prospect",
            "source_reference": "test source", "permission": "owner_reviewed",
            "permission_reference": "test permission", "owner": "Owner",
            "markets": ["Fort Wayne, IN"],
        })
        event = self.relationships.interact(profile["relationship_id"], {
            "request_key": key(), "profile_id": profile["id"], "direction": "incoming",
            "outcome": "interested", "note": "Synthetic price discussion",
            "evidence_reference": "test-only conversation", "occurred_on": business_today().isoformat(),
        })
        return profile, event

    def property(self):
        return self.app.create_property({"address": "100 Synthetic Ave", "city": "Fort Wayne", "state": "IN"})

    def test_empty_port_state(self):
        market = market_state(self.app.state(), self.relationships.state(), self.book.observations())
        self.assertEqual(market["markets"], [])
        self.assertEqual(market["contact_book"], [])

    def test_observation_requires_source_and_deduplicates(self):
        p, e = self.buyer()
        prop = self.property()
        values = {
            "request_key": key(), "property_id": prop["id"], "relationship_id": p["relationship_id"],
            "event_id": e["id"], "kind": "written_offer", "group": "builder", "amount": "24000",
            "source_note": "Owner-reviewed synthetic offer", "owner_confirmed_exact_price": True,
        }
        with self.assertRaises(ValueError):
            self.book.record({**values, "owner_confirmed_exact_price": False})
        with self.assertRaises(LookupError):
            self.book.record({**values, "event_id": key()})
        saved = self.book.record(values)
        self.assertEqual(saved, self.book.record(values))
        with self.assertRaises(ValueError):
            self.book.record({**values, "request_key": key()})
        m = market_state(self.app.state(), self.relationships.state(), self.book.observations())["markets"][0]
        self.assertEqual(m["prices"][0]["amount_usd"], 24000)
        self.assertEqual(m["budgets"], [])
        self.assertEqual(next(g for g in m["price_groups"] if g["kind"] == "written_offer" and g["group"] == "builder")["count"], 1)
        later = self.relationships.interact(p["relationship_id"], {
            "request_key": key(), "profile_id": p["id"], "event_id": e["id"], "direction": "incoming",
            "outcome": "not_interested", "note": "Synthetic withdrawal",
            "evidence_reference": "test withdrawal", "occurred_on": business_today().isoformat(),
        })
        self.book.record({**values, "request_key": key(), "event_id": later["id"], "kind": "withdrawn"})
        m = market_state(self.app.state(), self.relationships.state(), self.book.observations())["markets"][0]
        self.assertEqual(m["prices"], [])

    def test_qualified_budget_separate_from_parcel_prices(self):
        p,e=self.buyer()
        self.relationships.qualify_buyer(p["relationship_id"], {
            "request_key": key(), "profile_id": p["id"], "event_id": e["id"],
            "markets": ["Fort Wayne, IN"], "strategies": ["assignment"], "property_types": ["land"],
            "max_total_price": 30000, "max_repairs": 0, "funding_status": "unverified",
            "review_note": "Synthetic criteria", "owner_confirmed_criteria": True,
        })
        m=market_state(self.app.state(),self.relationships.state(),[])["markets"][0]
        self.assertEqual(m["budgets"][0]["amount_usd"],30000)
        self.assertEqual(m["prices"],[])
        expired=market_state(self.app.state(), self.relationships.state(), [], now=datetime.now(timezone.utc)+timedelta(days=91))
        self.assertEqual(expired["markets"],[])

    def test_price_validation(self):
        for value in (True, "-1", "NaN", "Infinity", "1.001", None):
            with self.assertRaises(ValueError):
                amount_cents(value)

    def test_parcel_connector_bounded_and_failure_truthful(self):
        subdivision, url = parcel_query("Vero Lake Estates")
        self.assertEqual(subdivision, "VERO LAKE ESTATES")
        self.assertTrue(url.startswith(LAYER + "/query?"))
        with self.assertRaises(ValueError):
            parcel_query("x' OR 1=1")
        def fetch(url, accept, limit):
            return json.dumps({"features":[{"attributes":{"PP_PIN":"TEST", "DOR_DESC":"VACANT RESIDENTIAL","OWNER_NAME":"Synthetic"}}]}).encode(),"application/json",url
        research=PortParcelResearch(self.app.database,fetch)
        result=research.search({"subdivision":"Vero Lake Estates"})
        self.assertEqual(result["status"],"success")
        self.assertEqual(result["parcels"][0]["PP_PIN"],"TEST")
        self.assertFalse(result["availability_verified"])
        self.assertEqual(research.search({"subdivision":"Vero Lake Estates"})["id"],result["id"])
        research.fetcher=lambda *args: (_ for _ in ()).throw(OSError())
        failed=research.search({"subdivision":"Synthetic Subdivision"})
        self.assertEqual(failed["status"],"failed")
        self.assertEqual(failed["parcels"],[])

    def test_outreach_draft_requires_review_and_port_sender(self):
        p,e=self.buyer()
        values={"request_key":key(),"profile_id":p["id"],"event_id":e["id"],
                "port_outreach":{"purpose":"buyer","market":"Fort Wayne, IN",
                                 "business_postal_address":"Synthetic postal address",
                                 "owner_confirmed_source_and_address":True}}
        with self.assertRaises(ValueError):
            self.relationships.save_draft(p["relationship_id"],{**values,"port_outreach":{**values["port_outreach"],"market":"Other market"}})
        draft=self.relationships.save_draft(p["relationship_id"],values)
        self.assertIn("price limits per lot",draft["body"])
        self.assertIn("opt out",draft["body"])
        review=self.relationships.review_draft(p["relationship_id"],{
            "request_key":key(),"draft_id":draft["id"],"decision":"approved","reviewer":"Owner","note":"Test review",
        })
        send={"request_key":key(),"draft_id":draft["id"],"review_id":review["id"],"owner_confirmed_send":True}
        with self.assertRaises(ValueError):
            self.relationships.reserve_send(p["relationship_id"],send,"other@example.test")
        self.assertTrue(self.relationships.reserve_send(p["relationship_id"],send,"nationwideport@gmail.com")["created"])

    def test_contract_draft_requires_professional_record_and_blocks_superseded_version(self):
        p,e=self.buyer()
        prop=self.property()
        did=self.app.create_deal({"property_id": prop["id"], "strategy": "assignment"})["id"]
        self.app.underwrite(did, {
            "property_type":"single_family","expected_exit_price":240000,
            "buyer_repairs":30000,"buyer_funding_holding":8000,"buyer_closing":5000,
            "buyer_selling_costs":10000,"buyer_minimum_profit":42000,"target_assignment_fee":20000,
            "owner_transaction_costs":4000,"partner_payout_allowance":2000,"contingency":2000,
            "desired_owner_net":10000,"basis":"Synthetic transaction fixture",
        })
        self.app.save_financial_plan(did, {
            "seller_price":125000,"assignment_fee":20000,"planned_cash_at_risk":6000,
            "max_cash_at_risk":10000,"basis":"Synthetic plan",
        })
        self.app.advance_deal(did,{"stage":"offer_decision","note":"Owner reviewed"})
        d=next(d for d in self.app.state()["deals"] if d["id"]==did)
        payload={
            "request_key":key(),"previous_id":"","underwriting_id":d["underwriting"]["id"],
            "financial_plan_id":d["finance"]["plan"]["id"],"document_kind":"purchase_agreement",
            "document_reference":"https://example.test/restricted-contract","version_reference":"test-v1",
            "status":"reviewed","signature_status":"not_signed","title_status":"unknown",
            "professional_review_reference":"synthetic attorney review","title_review_reference":"",
            "closing_professional":"Synthetic Closing","effective_on":"","expires_on":"",
            "note":"Synthetic professional review","owner_confirmed_review":True,
        }
        doc=self.app.save_transaction_document(did,payload)
        draft_values={"request_key":key(),"profile_id":p["id"],"event_id":e["id"],
                      "contract_document_id":doc["id"],"owner_confirmed_recipient_and_secure_link":True}
        with self.assertRaises(ValueError):
            self.relationships.save_draft(p["relationship_id"],{**draft_values,"owner_confirmed_recipient_and_secure_link":False})
        draft=self.relationships.save_draft(p["relationship_id"],draft_values)
        self.assertIn(payload["document_reference"],draft["body"])
        self.assertEqual(draft["contract_document_id"],doc["id"])
        self.app.save_transaction_document(did,{**payload,"request_key":key(),"previous_id":doc["id"],"version_reference":"test-v2"})
        row=self.relationships.state()["relationships"][0]["saved_drafts"][0]
        self.assertIn("Contract version or deal terms are no longer current",row["review_blockers"])
        with self.assertRaises(ValueError):
            self.relationships.review_draft(p["relationship_id"],{
                "request_key":key(),"draft_id":draft["id"],"decision":"approved","reviewer":"Owner","note":"Test",
            })

    def test_http_port_routes_fail_closed_and_authenticated_desk_works(self):
        for secret in ("", "private-test-secret-123456789"):
            auth=OwnerAuth(secret=secret)
            server=create_server(self.app.database.path,port=0,application=self.app,auth=auth)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            origin="http://127.0.0.1:"+str(server.server_address[1])
            try:
                with self.assertRaises(HTTPError) as error:
                    urlopen(origin+"/api/port/desk")
                self.assertEqual(error.exception.code,401 if secret else 503)
                if secret:
                    headers={"Cookie": SESSION_COOKIE+"="+auth.issue()}
                    request=Request(origin+"/api/port/desk",headers=headers)
                    with urlopen(request) as response:
                        desk=json.load(response)
                    self.assertEqual(desk["market"]["markets"],[])
                    with urlopen(Request(origin+"/admin",headers=headers)) as response:
                        self.assertIn(b"Market &amp; deal intelligence".replace(b"&amp;",b"&"),response.read())
                    request=Request(origin+"/api/port/prices",data=b"{}",headers={**headers,"Content-Type":"application/json"},method="POST")
                    with self.assertRaises(HTTPError) as error:
                        urlopen(request)
                    self.assertEqual(error.exception.code,403)
            finally:
                server.shutdown();server.server_close();thread.join()


if __name__ == "__main__":
    unittest.main()
