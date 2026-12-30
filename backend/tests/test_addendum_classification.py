import unittest

from app.collectors.addenda.classification import (
    AddendumMatch,
    classify_addendum,
)


class TestAddendumClassification(unittest.TestCase):
    def test_numbered_primary_addenda(self):
        for title, filename, number in [
            ("Addendum 1", "HHS0015911_Addendum_04072025.docx", "1"),
            ("Solicitation Addendum NO. 1", "Addendum_NO. 1.pdf", "1"),
            ("Amendment 1", "Amendment_1.doc", "1"),
            ("Addendum 5", "Addendum 5_Complete.pdf", "5"),
            ("Addendum No. 001", "Addendum_001.pdf", "1"),
            ("Addendum #2", "RFP_Addendum-2.pdf", "2"),
            ("554-27-003 Addendum 1- Questions and Answers", "Q&A.pdf", "1"),
        ]:
            with self.subTest(title=title):
                self.assertEqual(
                    classify_addendum(title, filename),
                    AddendumMatch(number, primary=True),
                )

    def test_numbered_supporting_documents(self):
        for title in [
            "PCS 137 IFB Solicitation Per Addendum NO. 1",
            "Exhibit C Pricing Sheet Per Addendum NO. 1",
            "Attachment to Addendum 1",
        ]:
            with self.subTest(title=title):
                self.assertEqual(
                    classify_addendum(title, "support.pdf"),
                    AddendumMatch("1", primary=False),
                )

    def test_acknowledgment_forms_are_not_addenda(self):
        for title in [
            "Solicitation Addendum Acknowledgement",
            "Addendum 1 Acknowledgment Form",
        ]:
            with self.subTest(title=title):
                self.assertIsNone(classify_addendum(title, "form.pdf"))

    def test_filename_only_match(self):
        self.assertEqual(
            classify_addendum("Specifications", "Addendum_02.pdf"),
            AddendumMatch("2", primary=False),
        )

    def test_ambiguous_or_missing_numbers(self):
        for title, filename in [
            ("Original specifications", "specifications.pdf"),
            ("Addendum", "Addendum.pdf"),
            ("Addendum 1", "Addendum_2.pdf"),
            ("Addendum 1 and Addendum 2", "notice.pdf"),
            ("Addenda 1-2", "notice.pdf"),
            ("Addendum 1 and 2", "notice.pdf"),
            ("Addendum 1.2", "notice.pdf"),
            ("Addendum", "Addendum_04072025.pdf"),
            ("Addendum 0", "notice.pdf"),
        ]:
            with self.subTest(title=title, filename=filename):
                self.assertIsNone(classify_addendum(title, filename))
