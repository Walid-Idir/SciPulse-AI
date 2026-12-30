"""Générateur de rapport PDF binaire téléchargeable (`fpdf2`) pour l'analyse de tendances."""

from __future__ import annotations

from pathlib import Path

from fpdf import FPDF

from app.models.schemas import Article, TrendReport


def _find_unicode_fonts() -> tuple[Path | None, Path | None]:
    """Localise une police TrueType Unicode (Windows Segoe UI / Arial ou Linux DejaVu)."""
    candidates = [
        (Path("C:/Windows/Fonts/segoeui.ttf"), Path("C:/Windows/Fonts/segoeuib.ttf")),
        (Path("C:/Windows/Fonts/arial.ttf"), Path("C:/Windows/Fonts/arialbd.ttf")),
        (
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ),
    ]
    for reg, bold in candidates:
        if reg.exists() and bold.exists():
            return reg, bold
    return None, None


def _sanitize_for_core_font(text: str) -> str:
    """Remplace les caractères hors Latin-1 uniquement si aucune police TTF Unicode n'est trouvée."""
    replacements = {
        "\u2014": "-",
        "\u2013": "-",
        "\u2019": "'",
        "\u2018": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "-",
        "\u00ab": '"',
        "\u00bb": '"',
        "\u2026": "...",
        "\u2192": "->",
        "\u0153": "oe",
        "\u0152": "OE",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    return text.encode("latin-1", errors="replace").decode("latin-1")


class _SciPulsePDF(FPDF):
    """Mise en page PDF professionnelle avec en-tête et pied de page numéroté."""

    def __init__(self, *, font_family: str, use_unicode: bool) -> None:
        super().__init__(orientation="P", unit="mm", format="A4")
        self._font_family = font_family
        self._use_unicode = use_unicode
        self.set_margins(left=15, top=15, right=15)
        self.set_auto_page_break(auto=True, margin=18)

    def clean(self, text: str) -> str:
        return text if self._use_unicode else _sanitize_for_core_font(text)

    def write_block(
        self,
        text: str,
        *,
        h: float = 5.2,
        fill: bool = False,
        padding: float = 0.0,
    ) -> None:
        """Écrit un bloc multi-lignes en réinitialisant toujours le curseur sur la marge gauche."""
        self.set_x(self.l_margin)
        usable_w = self.w - self.l_margin - self.r_margin
        self.multi_cell(
            usable_w,
            h,
            self.clean(text),
            fill=fill,
            padding=padding,
            new_x="LMARGIN",
            new_y="NEXT",
        )

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font(self._font_family, "", 8)
        self.set_text_color(120, 120, 130)
        self.cell(
            0,
            6,
            self.clean(
                f"SciPulse AI — Rapport de Veille Scientifique & Tendances  |  Page {self.page_no()}"
            ),
            align="C",
        )


def generate_trend_report_pdf(
    report: TrendReport,
    articles_by_id: dict[str, Article],
) -> bytes:
    """Génère le fichier PDF complet du `TrendReport` et retourne ses octets."""
    reg_font, bold_font = _find_unicode_fonts()
    use_unicode = reg_font is not None and bold_font is not None
    family = "ReportUnicode" if use_unicode else "Helvetica"

    pdf = _SciPulsePDF(font_family=family, use_unicode=use_unicode)
    if use_unicode and reg_font and bold_font:
        pdf.add_font(family, "", str(reg_font))
        pdf.add_font(family, "B", str(bold_font))

    pdf.add_page()
    usable_w = pdf.w - pdf.l_margin - pdf.r_margin

    # Bandeau titre supérieur
    pdf.set_fill_color(30, 27, 75)
    pdf.set_text_color(255, 255, 255)
    pdf.rect(0, 0, pdf.w, 34, style="F")
    pdf.set_xy(pdf.l_margin, 8)
    pdf.set_font(family, "B", 15)
    pdf.cell(
        usable_w,
        9,
        pdf.clean(f"Rapport de Veille Scientifique — {report.domaine}"),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.set_font(family, "", 9)
    pdf.set_text_color(199, 210, 254)
    pdf.cell(
        usable_w,
        6,
        pdf.clean(
            f"Confiance globale : {report.niveau_confiance_global.upper()}  |  "
            f"{report.stats_quantitatives.total_articles} articles  |  "
            f"{len(report.citations_verifiees)} citations vérifiées"
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )

    pdf.set_y(40)
    pdf.set_text_color(30, 41, 59)

    def section_heading(title: str) -> None:
        pdf.ln(3)
        pdf.set_x(pdf.l_margin)
        pdf.set_font(family, "B", 12)
        pdf.set_text_color(49, 46, 129)
        pdf.cell(usable_w, 7, pdf.clean(title), new_x="LMARGIN", new_y="NEXT")
        pdf.set_draw_color(203, 213, 225)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
        pdf.ln(3)
        pdf.set_text_color(30, 41, 59)

    # 1. Synthèse exécutive
    section_heading("1. Synthèse exécutive (RAG)")
    pdf.set_fill_color(241, 245, 249)
    pdf.set_font(family, "", 9.5)
    pdf.write_block(report.synthese_executive, h=5.5, fill=True, padding=3)
    if report.justification_confiance:
        pdf.ln(2)
        pdf.set_font(family, "", 8.5)
        pdf.set_text_color(100, 116, 139)
        pdf.write_block(f"Justification confiance : {report.justification_confiance}", h=4.5)
        pdf.set_text_color(30, 41, 59)

    # 2. Analyse quantitative
    section_heading("2. Analyse quantitative par thème")
    col_w = [
        usable_w * 0.46,
        usable_w * 0.12,
        usable_w * 0.12,
        usable_w * 0.15,
        usable_w * 0.15,
    ]
    headers = ["Thème", "Articles", "Part", "Croissance", "Statut"]

    pdf.set_x(pdf.l_margin)
    pdf.set_fill_color(224, 231, 255)
    pdf.set_text_color(30, 27, 75)
    pdf.set_font(family, "B", 9)
    for w, h_txt in zip(col_w, headers):
        pdf.cell(w, 7, pdf.clean(h_txt), border=1, fill=True)
    pdf.ln()

    pdf.set_font(family, "", 8.5)
    pdf.set_text_color(30, 41, 59)
    for t in report.stats_quantitatives.themes:
        pdf.set_x(pdf.l_margin)
        name = t.nom_theme if len(t.nom_theme) <= 44 else t.nom_theme[:41] + "..."
        growth_str = f"{t.taux_croissance_pct:+.1f}%"
        row_vals = [
            name,
            str(t.nb_articles_total),
            f"{t.part_corpus_pct}%",
            growth_str,
            t.statut.upper(),
        ]
        for w, val in zip(col_w, row_vals):
            pdf.cell(w, 6.5, pdf.clean(val), border=1)
        pdf.ln()

    # 3. Tendances actuelles
    if report.tendances_actuelles:
        section_heading("3. Tendances actuelles observées")
        pdf.set_font(family, "", 9.5)
        for trend in report.tendances_actuelles:
            pdf.write_block(f"• {trend}", h=5.0)
            pdf.ln(1.2)

    # 4. Prédictions à 1-3 ans
    if report.predictions:
        section_heading("4. Prédictions argumentées à horizon 1-3 ans")
        for idx, pred in enumerate(report.predictions, start=1):
            pdf.set_font(family, "B", 10)
            pdf.set_text_color(15, 23, 42)
            pdf.write_block(f"{idx}. {pred.titre}", h=5.5)

            pdf.set_font(family, "", 8.5)
            pdf.set_text_color(79, 70, 229)
            src_str = ", ".join(f"[{s}]" for s in pred.sources) or "Aucune"
            pdf.write_block(
                f"Horizon : {pred.horizon}  |  Confiance : {pred.niveau_confiance.upper()}  |  Sources : {src_str}",
                h=4.6,
            )

            pdf.set_font(family, "", 9.5)
            pdf.set_text_color(30, 41, 59)
            pdf.write_block(pred.description, h=5.2)
            pdf.ln(3)

    # 5. Bibliographie des sources vérifiées
    cited_ids = report.citations_verifiees or list(articles_by_id.keys())
    if cited_ids:
        section_heading(f"5. Bibliographie des sources vérifiées ({len(cited_ids)})")
        pdf.set_font(family, "", 8.5)
        for cid in cited_ids:
            art = articles_by_id.get(cid)
            if art is None:
                continue
            authors = ", ".join(art.auteurs[:3]) + (" et al." if len(art.auteurs) > 3 else "")
            line = f"[{art.id}] ({art.annee}) {art.titre} — {authors}"
            if art.doi:
                line += f" (DOI: {art.doi})"
            pdf.write_block(line, h=4.6)
            pdf.ln(1)

    return bytes(pdf.output())
