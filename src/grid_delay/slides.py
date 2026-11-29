"""German PowerPoint slides from the result tables of one run.

Usage:
    python -m grid_delay.slides RESULTS_DIR OUTPUT.pptx [--config config/study.yaml]

Every result on the slides is read from ``summary.csv``, ``fleet.csv``,
``branch_loading.csv`` and, if present, ``equal_costs.csv``.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd
import yaml
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.util import Inches, Pt

TEXT = RGBColor(0x19, 0x19, 0x19)
MUTED = RGBColor(0x55, 0x55, 0x55)
# validated default categorical order: one fixed colour per scenario
COLORS = {
    "A": RGBColor(0x25, 0x7D, 0xE0),
    "B": RGBColor(0xF4, 0x72, 0x30),
    "C": RGBColor(0x00, 0xB8, 0x94),
}
REGIONS = {
    "DE1": "Baden-Württemberg",
    "DE2": "Bayern",
    "DE3": "Berlin",
    "DE4": "Brandenburg",
    "DE5": "Bremen",
    "DE6": "Hamburg",
    "DE7": "Hessen",
    "DE8": "Mecklenburg-Vorpommern",
    "DE9": "Niedersachsen",
    "DEA": "Nordrhein-Westfalen",
    "DEB": "Rheinland-Pfalz",
    "DEC": "Saarland",
    "DED": "Sachsen",
    "DEE": "Sachsen-Anhalt",
    "DEF": "Schleswig-Holstein",
    "DEG": "Thüringen",
    "AT": "Österreich",
    "BE": "Belgien",
    "CH": "Schweiz",
    "CZ": "Tschechien",
    "DK": "Dänemark",
    "FR": "Frankreich",
    "LU": "Luxemburg",
    "NL": "Niederlande",
    "NO": "Norwegen",
    "PL": "Polen",
    "SE": "Schweden",
}
TECHNOLOGIES = (
    ("Wind an Land", ["onwind"]),
    ("Wind auf See", ["offwind-ac", "offwind-dc", "offwind-float"]),
    ("Photovoltaik", ["solar", "solar-hsat"]),
    ("Gas", ["CCGT", "OCGT"]),
    ("Braunkohle", ["lignite"]),
    ("Steinkohle", ["coal"]),
    ("Biomasse", ["biomass"]),
)


def german(value: float, digits: int = 1) -> str:
    """Number in German notation, for example 1.234,5."""
    text = f"{value:,.{digits}f}"
    if text.startswith("-") and float(text.replace(",", "")) == 0:
        text = text[1:]
    return text.replace(",", " ").replace(".", ",").replace(" ", ".")


def signed(value: float, digits: int = 1) -> str:
    """Difference with an explicit sign."""
    text = german(value, digits)
    return text if text.startswith("-") or float(value) == 0 else "+" + text


def region_name(bus: str) -> str:
    code = bus.split(" ")[0].removesuffix("AC")
    return REGIONS.get(code, code)


def period_label(hours: float) -> str:
    return "pro Jahr" if hours >= 8700 else f"in {german(hours / 24, 0)} Tagen"


def branch_label(name: str, row: pd.Series, corridors: dict[str, list[str]]) -> str:
    ends = f"{region_name(row.bus0)} – {region_name(row.bus1)}"
    for corridor, links in corridors.items():
        if name in links:
            return f"HGÜ {corridor}: {ends}"
    kind = "HGÜ" if row.component == "Link" else "Drehstrom"
    return f"{kind}: {ends}"


def busiest_branches(
    loading: pd.DataFrame, corridors: dict[str, list[str]], count: int = 8
) -> pd.DataFrame:
    """Branches of the zone with the highest mean loading in the reference case.

    Parallel lines between the same two buses are summarised by their capacity
    weighted mean loading.
    """
    data = loading.copy()
    data["label"] = [
        branch_label(str(name), row, corridors) for name, row in data.iterrows()
    ]
    data["flow"] = data.mean_loading * data.capacity_mw
    grouped = data.groupby(["label", "scenario"])[["flow", "capacity_mw"]].sum()
    table = (grouped.flow / grouped.capacity_mw).unstack("scenario")
    return table.sort_values("A", ascending=False).head(count)


class Deck:
    def __init__(self) -> None:
        self.prs = Presentation()
        self.prs.slide_width = Inches(13.333)
        self.prs.slide_height = Inches(7.5)

    def slide(self, title: str):
        slide = self.prs.slides.add_slide(self.prs.slide_layouts[5])
        shape = slide.shapes.title
        shape.left, shape.top = Inches(0.6), Inches(0.35)
        shape.width, shape.height = Inches(12.1), Inches(0.9)
        shape.text = title
        paragraph = shape.text_frame.paragraphs[0]
        paragraph.font.size = Pt(26)
        paragraph.font.bold = True
        paragraph.font.color.rgb = TEXT
        paragraph.alignment = 1
        return slide

    @staticmethod
    def text(slide, lines, left, top, width, height, size=18, color=TEXT):
        box = slide.shapes.add_textbox(
            Inches(left), Inches(top), Inches(width), Inches(height)
        )
        frame = box.text_frame
        frame.word_wrap = True
        for i, line in enumerate(lines):
            paragraph = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
            paragraph.text = line
            paragraph.font.size = Pt(size)
            paragraph.font.color.rgb = color
            paragraph.space_after = Pt(8)

    @staticmethod
    def table(slide, rows, left, top, widths, size=14):
        shape = slide.shapes.add_table(
            len(rows),
            len(rows[0]),
            Inches(left),
            Inches(top),
            Inches(sum(widths)),
            Inches(0.38 * len(rows)),
        )
        table = shape.table
        for j, width in enumerate(widths):
            table.columns[j].width = Inches(width)
        for i, row in enumerate(rows):
            for j, value in enumerate(row):
                cell = table.cell(i, j)
                cell.text = str(value)
                paragraph = cell.text_frame.paragraphs[0]
                paragraph.font.size = Pt(size)
                paragraph.alignment = 1 if j == 0 else 3

    @staticmethod
    def bars(
        slide,
        title,
        categories,
        series,
        place,
        digits=1,
        point_keys=(),
    ):
        left, top, width, height = place
        data = CategoryChartData()
        data.categories = categories
        for name, values in series.items():
            data.add_series(name, values)
        frame = slide.shapes.add_chart(
            XL_CHART_TYPE.COLUMN_CLUSTERED,
            Inches(left),
            Inches(top),
            Inches(width),
            Inches(height),
            data,
        )
        chart = frame.chart
        chart.font.size = Pt(14)
        chart.font.color.rgb = TEXT
        chart.has_title = True
        chart.chart_title.text_frame.text = title
        chart.chart_title.text_frame.paragraphs[0].font.size = Pt(15)
        chart.has_legend = len(series) > 1
        if chart.has_legend:
            chart.legend.position = XL_LEGEND_POSITION.BOTTOM
            chart.legend.include_in_layout = False
        axis = chart.value_axis
        axis.has_major_gridlines = False
        axis.visible = False
        axis.minimum_scale = min(0.0, min(min(v) for v in series.values()) * 1.15)
        plot = chart.plots[0]
        plot.gap_width = 60
        plot.overlap = -8
        plot.has_data_labels = True
        plot.data_labels.number_format = "#,##0" + (
            "." + "0" * digits if digits else ""
        )
        plot.data_labels.number_format_is_linked = False
        plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
        for key, serie in zip(series, plot.series):
            serie.format.fill.solid()
            serie.format.fill.fore_color.rgb = COLORS[key.split(" ")[0]]
            serie.invert_if_negative = False
        # a single series whose categories are scenarios keeps the scenario colours
        for index, key in enumerate(point_keys):
            fill = plot.series[0].points[index].format.fill
            fill.solid()
            fill.fore_color.rgb = COLORS[key]


def build(results: Path, output: Path, config: dict) -> None:
    summary = pd.read_csv(results / "summary.csv", index_col="metric")
    fleet = pd.read_csv(results / "fleet.csv", index_col="carrier")
    loading = pd.read_csv(results / "branch_loading.csv", index_col="branch")
    keys = list(config["scenarios"])
    labels = {k: f"{k} {config['scenarios'][k]['label']}" for k in keys}
    period = period_label(summary.loc["period_hours", "A"])

    def value(metric: str, key: str) -> float:
        return float(summary.loc[metric, key])

    def row(label: str, metric: str, digits: int = 1) -> list[str]:
        return [label] + [german(value(metric, k), digits) for k in keys]

    def difference(metric: str, key: str, digits: int = 1) -> str:
        return signed(value(metric, key) - value(metric, "A"), digits)

    deck = Deck()

    slide = deck.slide("Verzögerter Netzausbau 2030: Folgen für die 50Hertz-Regelzone")
    deck.text(
        slide,
        [
            (
                "Frage: Was bedeutet es für Abregelung, Leitungsbelastung, Knotenpreise "
                "und Systemkosten, wenn HGÜ-Korridore 2030 fehlen?"
            ),
            f"{labels['A']} (Vergleichsfall)",
            *[
                f"{labels[k]}: Abregelung in der Zone "
                f"{difference('zone_vre_curtailed_twh', k)} TWh, Betriebskosten "
                f"{difference('system_operating_cost_meur', k, 0)} Mio. €"
                for k in keys[1:]
            ],
        ],
        0.6,
        1.4,
        12.1,
        2.0,
    )
    deck.table(
        slide,
        [
            [f"Kennzahl ({period})", *keys],
            row(
                "Abregelung Wind und PV, 50Hertz-Zone (TWh)",
                "zone_vre_curtailed_twh",
                2,
            ),
            row(
                "Abregelung Wind und PV, übriges Deutschland (TWh)",
                "rest_vre_curtailed_twh",
                2,
            ),
            row(
                "Betriebskosten Gesamtsystem (Mio. €)", "system_operating_cost_meur", 0
            ),
            row("Nettoexport 50Hertz-Zone (TWh)", "zone_net_exports_twh", 1),
        ],
        0.6,
        3.7,
        [6.6, *[1.7] * len(keys)],
        16,
    )
    deck.text(
        slide,
        [
            (
                "Stilisierte Studie auf offenen Daten mit einem Wetterjahr (2013). Keine "
                "Prognose, kein Netzentwicklungsplan und keine Position von 50Hertz."
            ),
            "Mikhail Serikov, eigenes Projekt",
        ],
        0.6,
        6.0,
        12.1,
        1.1,
        14,
        MUTED,
    )

    slide = deck.slide("Methodik")
    deck.text(
        slide,
        [
            "Modell: PyPSA-Eur v2026.11.1, nur Strom, Löser HiGHS",
            "Deutschland nach Bundesländern, 11 Nachbarländer mit je einem Knoten",
            "Wetter und Stromnachfrage 2013, Zeitschritt 6 Stunden",
            (
                "A: Park kostenoptimal ergänzt; Ausgangspark laut Anlagenregister mit "
                "gemeldeten Inbetriebnahmen bis 2030, Solar in Deutschland auf dem "
                "Stand Ende 2025 (117 GW); CO2-Preis 100 €/t als Annahme"
            ),
            "B und C: derselbe Park, nur der Betrieb wird neu optimiert",
            (
                "Netz: Vorhaben mit Inbetriebnahme bis 2030, kein zusätzlicher Ausbau; "
                "Drehstromleitungen zu höchstens 70 % belastbar"
            ),
            "Nicht gedeckte Last wird mit 10.000 €/MWh bewertet (Annahme)",
        ],
        0.6,
        1.5,
        7.4,
        5.4,
        17,
    )
    rows = [["Leistung in A (GW)", "50Hertz", "Deutschland"]]
    for label, carriers in TECHNOLOGIES:
        sums = fleet.reindex(carriers).fillna(0.0).sum()
        rows.append([label, german(sums.zone_gw), german(sums.germany_gw)])
    deck.table(slide, rows, 8.4, 1.6, [2.1, 1.1, 1.3], 14)

    slide = deck.slide("Abregelung von Wind- und Solarstrom")
    deck.bars(
        slide,
        f"Abgeregelte Energie {period} in TWh",
        ["50Hertz-Zone", "Übriges Deutschland"],
        {
            k: [value("zone_vre_curtailed_twh", k), value("rest_vre_curtailed_twh", k)]
            for k in keys
        },
        (0.6, 1.4, 8.6, 5.6),
        2,
    )
    deck.text(
        slide,
        [labels[k] for k in keys]
        + ["50Hertz-Zone gegenüber A:"]
        + [f"{k}: {difference('zone_vre_curtailed_twh', k, 2)} TWh" for k in keys[1:]],
        9.5,
        2.0,
        3.3,
        3.3,
        15,
    )
    ties = results / "equal_costs.csv"
    if ties.exists():
        check = pd.read_csv(ties, index_col="metric")

        def deviation(metric: str) -> str:
            gaps = [abs(float(check.loc[metric, k]) - value(metric, k)) for k in keys]
            return german(max(gaps), 2)

        deck.text(
            slide,
            [
                (
                    "Prüfrechnung mit gleichen Kosten für Wind und PV: Abweichung in "
                    f"der Zone bis {deviation('zone_vre_curtailed_twh')} TWh, im "
                    "übrigen Deutschland bis "
                    f"{deviation('rest_vre_curtailed_twh')} TWh."
                )
            ],
            9.5,
            5.4,
            3.3,
            1.5,
            13,
            MUTED,
        )

    slide = deck.slide("Kosten, Nettoexport und Knotenpreise")
    cost = value("system_operating_cost_meur", "A")
    deck.bars(
        slide,
        f"Mehrkosten gegenüber A {period} (Mio. €)",
        [labels[k] for k in keys[1:]],
        {
            "A Mehrkosten": [
                value("system_operating_cost_meur", k) - cost for k in keys[1:]
            ]
        },
        (0.6, 1.4, 5.6, 4.6),
        0,
        keys[1:],
    )
    deck.table(
        slide,
        [
            [f"Kennzahl ({period})", *keys],
            row("Nettoexport 50Hertz-Zone (TWh)", "zone_net_exports_twh", 1),
            row("Mittlerer Knotenpreis 50Hertz (€/MWh)", "zone_price_eur_per_mwh"),
            row("Mittlerer Knotenpreis übriges DE (€/MWh)", "rest_price_eur_per_mwh"),
            row("Nicht gedeckte Last, System (GWh)", "system_load_shed_gwh", 1),
        ],
        6.4,
        1.8,
        [3.9, *[0.85] * len(keys)],
        14,
    )
    deck.text(
        slide,
        [
            (
                "Betriebskosten enthalten Brennstoffe und CO2-Preis, keine Investitionen "
                "und keinen Lastabwurf. Knotenpreise zeigen den Wert von Engpässen im "
                "Modell; sie sind keine Prognose für die deutsche Preiszone."
            )
        ],
        0.6,
        6.2,
        12.1,
        0.9,
        14,
        MUTED,
    )

    slide = deck.slide("Leitungsbelastung an der 50Hertz-Zone")
    table = busiest_branches(loading, config["corridor_links"])
    rows = [["Verbindung (mittlere Auslastung)", *keys]]
    for label, line in table.iterrows():
        rows.append(
            [label]
            + [
                "fehlt" if pd.isna(line.get(k)) else f"{german(100 * line[k], 0)} %"
                for k in keys
            ]
        )
    deck.table(slide, rows, 0.6, 1.5, [8.0, *[1.35] * len(keys)], 15)
    deck.text(
        slide,
        [
            (
                "Die in A am stärksten ausgelasteten Verbindungen, die in der Zone beginnen "
                "oder enden. Auslastung bezogen auf die nutzbare Kapazität. Engpässe "
                "innerhalb eines Bundeslandes sind in dieser Auflösung nicht sichtbar."
            )
        ],
        0.6,
        6.1,
        12.1,
        1.0,
        14,
        MUTED,
    )

    slide = deck.slide("Grenzen der Studie und nächste Schritte")
    deck.text(
        slide,
        [
            "Ein Wetterjahr; Nachfrage von 2013 ohne zusätzliche Elektrifizierung",
            "Ein Knoten je Bundesland, keine Netzverluste, n-1 nur pauschal über 70 %",
            "Knotenmodell ohne getrennte Nachbildung von Markt und Redispatch",
            "Der Park wird nicht an das verzögerte Netz angepasst",
            "Keine Wärmeauskopplung und keine Mindesterzeugung der Kraftwerke",
            (
                "Eigene Korrekturen an den Eingangsdaten: SuedOstLink nur einmal, neue "
                "HGÜ-Leitungen in beide Richtungen, Lage des Knotens Hamburg, "
                "Hansa PowerBridge entfernt, SuedOstLink+ erst 2032, Solar in "
                "Deutschland auf 117 GW angehoben"
            ),
            (
                "Nächste Schritte: mehrere Wetterjahre, feinere Auflösung in der Zone, "
                "Nachfrage 2030, Redispatch als eigener Rechenschritt"
            ),
        ],
        0.6,
        1.5,
        12.1,
        5.4,
        18,
    )

    deck.prs.core_properties.author = "Serikov Michael"
    deck.prs.core_properties.last_modified_by = "Serikov Michael"
    deck.prs.core_properties.title = "Verzögerter Netzausbau 2030, 50Hertz-Regelzone"
    output.parent.mkdir(parents=True, exist_ok=True)
    deck.prs.save(output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results_dir", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--config", type=Path, default=Path("config/study.yaml"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    build(args.results_dir, args.output, config)
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
