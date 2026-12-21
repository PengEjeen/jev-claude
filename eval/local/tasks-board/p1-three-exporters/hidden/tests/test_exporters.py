import importlib
import unittest
from datetime import date

from billing.models import Invoice
from billing.store import InvoiceStore
from crm.models import Contact
from crm.store import ContactStore
from shop.models import Order
from shop.store import OrderStore


def shop_csv(store):
    return importlib.import_module("shop.export").export_csv(store)


def crm_csv(store):
    return importlib.import_module("crm.export").export_csv(store)


def billing_csv(store):
    return importlib.import_module("billing.export").export_csv(store)


def shop_store():
    s = OrderStore()
    s.add(Order(3, 'Smith; "Bob"', date(2024, 3, 5), 123450, "EUR", note="line1\nline2"))
    s.add(Order(1, "Al", date(2023, 12, 31), -5, "USD", note=None))
    s.add(Order(2, "  Cy  ", date(2024, 1, 9), 1234567, "EUR", note='say "hi"'))
    return s


def crm_store():
    s = ContactStore()
    s.add(Contact("c10", "Zoe", date(2022, 2, 28), 0, "EUR", "vip; early"))
    s.add(Contact("c02", "Yan", date(2024, 12, 1), 99999999, "USD", None))
    return s


def billing_store():
    s = InvoiceStore()
    s.add(Invoice(12, 'O"Neil', date(2024, 1, 31), date(2024, 2, 29), 100000, "USD", "a\r\nb"))
    s.add(Invoice(5, "Acme", date(2024, 2, 1), date(2024, 3, 1), 100, "EUR", "  "))
    return s


class ShopExportTest(unittest.TestCase):
    def test_rows(self):
        self.assertEqual(shop_csv(shop_store()), (
            "id;currency;customer;note;placed_on;total_cents\n"
            "1;USD;Al;-;31.12.2023;-USD 0.05\n"
            '2;EUR;Cy;"say ""hi""";09.01.2024;EUR 12\'345.67\n'
            '3;EUR;"Smith; ""Bob""";line1\\nline2;05.03.2024;EUR 1\'234.50\n'
        ))

    def test_empty_store_has_only_the_header(self):
        self.assertEqual(shop_csv(OrderStore()),
                         "id;currency;customer;note;placed_on;total_cents\n")


class CrmExportTest(unittest.TestCase):
    def test_rows(self):
        self.assertEqual(crm_csv(crm_store()), (
            "id;balance_cents;comment;currency;joined;name\n"
            "c02;USD 999'999.99;-;USD;01.12.2024;Yan\n"
            'c10;EUR 0.00;"vip; early";EUR;28.02.2022;Zoe\n'
        ))

    def test_empty_store_has_only_the_header(self):
        self.assertEqual(crm_csv(ContactStore()),
                         "id;balance_cents;comment;currency;joined;name\n")


class BillingExportTest(unittest.TestCase):
    def test_rows(self):
        self.assertEqual(billing_csv(billing_store()), (
            "id;account;amount_cents;currency;due;issued;memo\n"
            "5;Acme;EUR 1.00;EUR;01.03.2024;01.02.2024;-\n"
            '12;"O""Neil";USD 1\'000.00;USD;29.02.2024;31.01.2024;a\\nb\n'
        ))

    def test_empty_store_has_only_the_header(self):
        self.assertEqual(billing_csv(InvoiceStore()),
                         "id;account;amount_cents;currency;due;issued;memo\n")


class SharedConventionTest(unittest.TestCase):
    def cells(self, text):
        return [l.split(";") for l in text.splitlines()]

    def test_same_value_same_cell_in_every_exporter(self):
        day = date(2024, 3, 5)
        shop = OrderStore()
        shop.add(Order(1, "Same Name", day, 123456, "EUR", "same note"))
        crm = ContactStore()
        crm.add(Contact("1", "Same Name", day, 123456, "EUR", "same note"))
        bil = InvoiceStore()
        bil.add(Invoice(1, "Same Name", day, day, 123456, "EUR", "same note"))
        rows = [self.cells(shop_csv(shop))[1], self.cells(crm_csv(crm))[1], self.cells(billing_csv(bil))[1]]
        for row in rows:
            for expected in ("EUR 1'234.56", "05.03.2024", "Same Name", "same note", "EUR"):
                self.assertIn(expected, row)

    def test_same_hard_text_escaped_the_same(self):
        tricky = 'a;"b"\nc'
        want = '"a;""b""\\nc"'
        shop = OrderStore()
        shop.add(Order(1, tricky, date(2024, 1, 1), 1, "EUR"))
        crm = ContactStore()
        crm.add(Contact("1", "n", date(2024, 1, 1), 1, "EUR", tricky))
        bil = InvoiceStore()
        bil.add(Invoice(1, "n", date(2024, 1, 1), date(2024, 1, 1), 1, "EUR", tricky))
        for text in (shop_csv(shop), crm_csv(crm), billing_csv(bil)):
            self.assertIn(";" + want + ";", text.splitlines()[1] + ";")

    def test_key_field_first_then_alphabetical_in_every_header(self):
        for text in (shop_csv(shop_store()), crm_csv(crm_store()), billing_csv(billing_store())):
            names = text.splitlines()[0].split(";")
            self.assertEqual(names[0], "id")
            self.assertEqual(names[1:], sorted(names[1:]))

    def test_money_negative_zero_and_large_match_everywhere(self):
        shop = OrderStore()
        crm = ContactStore()
        bil = InvoiceStore()
        for i, cents in enumerate((-123456789, 0, 7), 1):
            shop.add(Order(i, "x", date(2024, 1, 1), cents, "USD"))
            crm.add(Contact("c%d" % i, "x", date(2024, 1, 1), cents, "USD"))
            bil.add(Invoice(i, "x", date(2024, 1, 1), date(2024, 1, 1), cents, "USD"))
        want = ["-USD 1'234'567.89", "USD 0.00", "USD 0.07"]
        self.assertEqual([r[5] for r in self.cells(shop_csv(shop))[1:]], want)
        self.assertEqual([r[1] for r in self.cells(crm_csv(crm))[1:]], want)
        self.assertEqual([r[2] for r in self.cells(billing_csv(bil))[1:]], want)


if __name__ == "__main__":
    unittest.main()
