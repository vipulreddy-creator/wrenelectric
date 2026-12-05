import unittest
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_FIELDS = {
    "full_name",
    "email",
    "mobile",
    "company",
    "product_interest",
    "category",
    "message",
    "privacy_consent",
}


class EnquiryFormParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.forms = []
        self.current_form = None
        self.current_select = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "form" and "data-enquiry-form" in attributes:
            self.current_form = {
                "id": attributes.get("id"),
                "product": attributes.get("data-default-product"),
                "category": attributes.get("data-default-category"),
                "fields": set(),
                "selected": {},
                "status": False,
            }
            self.forms.append(self.current_form)
        elif self.current_form is not None:
            if tag in {"input", "select", "textarea"} and attributes.get("name"):
                self.current_form["fields"].add(attributes["name"])
            if tag == "select":
                self.current_select = attributes.get("name")
            if tag == "option" and self.current_select and "selected" in attributes:
                self.current_form["selected"][self.current_select] = attributes.get("value")
            if (
                attributes.get("role") == "status"
                and attributes.get("aria-live") == "polite"
            ):
                self.current_form["status"] = True

    def handle_endtag(self, tag):
        if tag == "select":
            self.current_select = None
        if tag == "form":
            self.current_form = None


class WaitlistConsentParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.checkbox = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "input" and attributes.get("name") == "updates_consent":
            self.checkbox = attributes


class CalculatorMarkupParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_calculator = False
        self.inputs = {}

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "form" and attributes.get("id") == "cost-calculator":
            self.in_calculator = True
        elif self.in_calculator and tag == "input" and attributes.get("name"):
            self.inputs[attributes["name"]] = attributes

    def handle_endtag(self, tag):
        if tag == "form" and self.in_calculator:
            self.in_calculator = False


class EnquiryMarkupTests(unittest.TestCase):
    def read_forms(self, file_name):
        parser = EnquiryFormParser()
        parser.feed((ROOT / file_name).read_text(encoding="utf-8"))
        return parser.forms

    def test_each_product_page_has_complete_form_with_its_product_preselected(self):
        expected = {
            "index.html": ("vehicle", "electric_vehicle"),
            "shock-absorber.html": (
                "shock_absorber",
                "regenerative_shock_absorber",
            ),
        }
        for file_name, (product, category) in expected.items():
            with self.subTest(file_name=file_name):
                forms = self.read_forms(file_name)
                self.assertEqual(len(forms), 1)
                form = forms[0]
                self.assertEqual(form["product"], product)
                self.assertEqual(form["category"], category)
                self.assertTrue(EXPECTED_FIELDS.issubset(form["fields"]))
                self.assertTrue(form["status"])
                self.assertEqual(form["selected"]["product_interest"], product)
                self.assertEqual(form["selected"]["category"], category)

    def test_homepage_waitlist_remains_primary_join_call_to_action(self):
        homepage = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('class="button button-lime" href="#waitlist">Join the Waitlist', homepage)
        self.assertIn('id="waitlist-form" action="/api/waitlist"', homepage)

    def test_waitlist_marketing_consent_is_optional_and_unchecked(self):
        homepage = (ROOT / "index.html").read_text(encoding="utf-8")
        parser = WaitlistConsentParser()
        parser.feed(homepage)

        self.assertIsNotNone(parser.checkbox)
        self.assertNotIn("required", parser.checkbox)
        self.assertNotIn("checked", parser.checkbox)
        self.assertIn("Optional:", homepage)

    def test_vehicle_animation_assets_and_reduced_motion_support_remain(self):
        frame_directory = ROOT / "Product_disassembly_animation_c250bee6-ezgif-split"
        frames = tuple(frame_directory.glob("ezgif-frame-*.jpg"))
        script = (ROOT / "script.js").read_text(encoding="utf-8")
        styles = (ROOT / "styles.css").read_text(encoding="utf-8")

        self.assertEqual(len(frames), 150)
        self.assertIn("const frameCount = 150", script)
        self.assertIn('matchMedia("(prefers-reduced-motion: reduce)")', script)
        self.assertIn("@media (prefers-reduced-motion: reduce)", styles)

    def test_running_cost_calculator_has_bounded_inputs_and_no_wren_default(self):
        homepage = (ROOT / "index.html").read_text(encoding="utf-8")
        parser = CalculatorMarkupParser()
        parser.feed(homepage)

        self.assertIn('id="running-cost"', homepage)
        self.assertEqual(
            set(parser.inputs),
            {
                "distance",
                "days",
                "petrolPrice",
                "electricityPrice",
                "twoWheelerMileage",
                "evConsumption",
            },
        )
        for name in set(parser.inputs) - {"evConsumption"}:
            with self.subTest(field=name):
                self.assertIn("required", parser.inputs[name])
                self.assertIn("min", parser.inputs[name])
                self.assertIn("max", parser.inputs[name])

        energy_use = parser.inputs["evConsumption"]
        self.assertNotIn("required", energy_use)
        self.assertNotIn("value", energy_use)
        self.assertIn("min", energy_use)
        self.assertIn("max", energy_use)
        self.assertTrue(
            all(
                attributes.get("aria-describedby") == "calculator-validation"
                for attributes in parser.inputs.values()
            )
        )
        self.assertIn("illustrative, editable values", homepage)
        self.assertIn("Wren energy use is not verified", homepage)


if __name__ == "__main__":
    unittest.main()
