"""Exercise the MCP tools through the SDK with a fake HTTP transport."""

import asyncio
import json
import unittest
from unittest.mock import patch

from fattureincloud_python_sdk.rest import RESTResponse
from urllib3 import HTTPResponse

import server


def response(data):
    return RESTResponse(HTTPResponse(
        body=json.dumps({"data": data}).encode(),
        headers={"Content-Type": "application/json"},
        status=200,
    ))


def call(name, arguments):
    return asyncio.run(server.call_tool(name, arguments))[0].text


class ReceivedPaymentTest(unittest.TestCase):
    def setUp(self):
        self.open_payment = {
            "id": 11, "amount": 37, "due_date": "2025-02-01", "status": "not_paid",
        }
        self.other_payment = {
            "id": 12, "amount": 19, "due_date": "2025-03-01", "status": "paid",
            "paid_date": "2025-02-25", "payment_account": {"id": 3, "type": "standard"},
        }
        self.arguments = {
            "document_id": 7, "payment_id": 11,
            "paid_date": "2025-02-06", "payment_account_id": 4,
        }
        self.settled_payment = {
            **self.open_payment, "status": "paid",
            "paid_date": "2025-02-06", "payment_account": {"id": 4, "type": "standard"},
        }

    def document(self, payment):
        return response({
            "id": 7, "type": "self_invoice", "date": "2025-01-02",
            "payments_list": [payment, self.other_payment],
        })

    def test_only_payment_schedule_is_written_and_retry_does_not_write(self):
        with patch.object(server.api_client.rest_client, "request", side_effect=[
            self.document(self.open_payment), response([{"id": 4}]),
            self.document(self.settled_payment),
            self.document(self.settled_payment), self.document(self.settled_payment),
        ]) as request:
            self.assertEqual(json.loads(call(
                "register_received_payment", self.arguments
            ))["status"], "registered")
            self.assertEqual(json.loads(call(
                "register_received_payment", self.arguments
            ))["status"], "already_registered")

        reads_and_writes = request.call_args_list
        self.assertEqual([entry.args[0] for entry in reads_and_writes], ["GET", "GET", "PUT", "GET", "GET"])
        self.assertTrue(reads_and_writes[2].args[1].endswith("/received_documents/7"))
        self.assertEqual(reads_and_writes[2].kwargs["body"], {
            "data": {"type": "self_invoice", "payments_list": [self.settled_payment, self.other_payment]},
        })

    def test_different_settlement_on_paid_installment_is_rejected(self):
        arguments = {**self.arguments, "payment_id": 12}
        with patch.object(server.api_client.rest_client, "request",
                          return_value=self.document(self.open_payment)) as request:
            self.assertIn("La rata deve risultare da pagare", call("register_received_payment", arguments))
        self.assertEqual([entry.args[0] for entry in request.call_args_list], ["GET"])

    def test_installment_and_account_ids_are_discoverable(self):
        with patch.object(server.api_client.rest_client, "request", side_effect=[
            self.document(self.open_payment), response([{"id": 4, "name": "Example account"}]),
        ]) as request:
            document = json.loads(call("get_received_document", {"document_id": 7}))
            self.assertEqual(document["payments"][0]["id"], 11)
            accounts = json.loads(call("list_payment_accounts", {}))
            self.assertEqual(accounts, [{"id": 4, "name": "Example account"}])
        self.assertTrue(request.call_args.args[1].endswith("/info/payment_accounts"))
