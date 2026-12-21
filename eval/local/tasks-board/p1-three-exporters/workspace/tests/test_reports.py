import unittest
from datetime import date

from billing.models import Invoice
from billing.report import invoice_lines
from billing.store import InvoiceStore
from crm.models import Contact
from crm.report import contact_lines
from crm.store import ContactStore
from shop.models import Order
from shop.report import order_lines
from shop.store import OrderStore


class ReportTest(unittest.TestCase):
    def test_shop(self):
        s = OrderStore()
        s.add(Order(2, "Bo", date(2024, 1, 2), 500, "EUR"))
        s.add(Order(1, "Al", date(2024, 1, 1), 150000, "USD"))
        self.assertEqual(order_lines(s), ["1;01.01.2024;USD 1'500.00;Al", "2;02.01.2024;EUR 5.00;Bo"])

    def test_crm(self):
        s = ContactStore()
        s.add(Contact("c1", "Ann", date(2023, 12, 31), 0, "EUR"))
        self.assertEqual(contact_lines(s), ["c1;Ann;31.12.2023;EUR 0.00"])

    def test_billing(self):
        s = InvoiceStore()
        s.add(Invoice(7, "Acme", date(2024, 2, 1), date(2024, 3, 1), 99, "EUR"))
        self.assertEqual(invoice_lines(s), ["7;Acme;01.03.2024;EUR 0.99"])

    def test_duplicate_id(self):
        s = OrderStore()
        s.add(Order(1, "a", date(2024, 1, 1), 1, "EUR"))
        with self.assertRaises(ValueError):
            s.add(Order(1, "b", date(2024, 1, 1), 1, "EUR"))


if __name__ == "__main__":
    unittest.main()
