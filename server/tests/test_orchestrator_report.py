"""An executor's report reaches the principal without losing whole sections (ORQ-03)."""

import unittest

from loro_api.orchestrator import MAX_REPORT_TO_PRINCIPAL, parse_report, report_prompt


class ReportLengthTests(unittest.TestCase):
    def test_long_sections_are_not_cut_at_800_characters(self) -> None:
        cambios = "cambio importante " * 120  # about 2,160 characters
        text = f"## Informe\nCambios: {cambios}\nComandos: pytest\nPendiente: nada\nRiesgos: ninguno"
        parsed = parse_report(text)
        # C-38: what does not fit is cut in the middle, so the start and the end both arrive.
        self.assertIn(cambios.strip()[:1000], parsed)
        self.assertIn(cambios.strip()[-600:], parsed)
        self.assertIn("loro_read_report", parsed)
        self.assertIn("Riesgos: ninguno", parsed)

    def test_the_whole_prompt_still_fits_the_principal_limit(self) -> None:
        big = "x" * 5000
        text = f"## Informe\nCambios: {big}\nComandos: {big}\nPendiente: {big}\nRiesgos: {big}"
        prompt = report_prompt(text, 1, 3, [])
        self.assertLessEqual(len(prompt), MAX_REPORT_TO_PRINCIPAL + 1000)
        self.assertIn("Riesgos:", prompt)

    def test_unstructured_text_keeps_its_end(self) -> None:
        text = "inicio " * 500 + "CONCLUSION FINAL"
        self.assertTrue(parse_report(text).endswith("CONCLUSION FINAL"))


if __name__ == "__main__":
    unittest.main()
