from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import xlsxwriter
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_DIRECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Mm, Pt, RGBColor

from .constants import STATUS_ICONS
from .database import LAST_SUBMISSION, DossierFlowRepository
from .i18n import Translator
from .utils import coalesce_text, date_db_to_display, fn_sort_key, natural_key, resource_path


# The colours of the icon, on paper.
INK, BRONZE, CREAM, BAND, LINE = "#1F1D1B", "#8C6D46", "#F1E8DA", "#FAF5EC", "#DDD2C2"
LOGO = "assets/logo.png"


@dataclass
class ExportSheetSpec:
    name: str    # of the sheet, in Excel
    title: str   # above the table, in Word
    headers: list[str]
    rows: list[list[str]]
    accent: str = BRONZE   # of the state, as in the window
    center_columns: tuple[int, ...] = ()
    merge_columns: tuple[int, ...] = ()
    date_columns: tuple[int, ...] = ()
    status_columns: tuple[int, ...] = ()
    merge_groups: list[tuple[int, int]] = field(default_factory=list)


def _shipment_status(translator: Translator, *, port_date: str, site_date: str) -> str:
    if site_date:
        return translator.t("export_status_delivered_site")
    if port_date:
        return translator.t("export_status_at_port")
    return translator.t("export_status_in_transit")


def _build_sheet_specs(repo: DossierFlowRepository, translator: Translator) -> list[ExportSheetSpec]:
    repo.cur.execute("SELECT code_ref, designation, COALESCE(remarques, '') AS remarques FROM ref")
    ref_rows = [
        [coalesce_text(row["code_ref"]), coalesce_text(row["designation"]), coalesce_text(row["remarques"])]
        for row in sorted(repo.cur.fetchall(), key=lambda item: natural_key(item["code_ref"]))
    ]

    repo.cur.execute(
        """
        SELECT r.code_ref, r.designation, COALESCE(r.remarques, '') AS remarques
        FROM ref r
        WHERE NOT EXISTS (
            SELECT 1 FROM fiches f WHERE f.ref_id = r.id
        )
        """
    )
    not_submitted_rows = [
        [coalesce_text(row["code_ref"]), coalesce_text(row["designation"]), coalesce_text(row["remarques"])]
        for row in sorted(repo.cur.fetchall(), key=lambda item: natural_key(item["code_ref"]))
    ]

    repo.cur.execute(
        """
        SELECT code_ref, fn_code, designation_snap, revision, date_envoi, COALESCE(ref_bordereau, '') AS ref_bordereau
        FROM fiches LEFT JOIN ref ON ref.id = fiches.ref_id
        WHERE stage=1
        """
    )
    in_progress_rows = [
        [
            coalesce_text(row["code_ref"]),
            coalesce_text(row["fn_code"]),
            coalesce_text(row["designation_snap"]),
            coalesce_text(row["revision"]),
            coalesce_text(row["date_envoi"]),
            coalesce_text(row["ref_bordereau"]),
        ]
        for row in sorted(repo.cur.fetchall(), key=lambda item: fn_sort_key(item["fn_code"]))
    ]

    repo.cur.execute(
        """
        SELECT code_ref, fn_code, designation_snap, revision, date_retour
        FROM fiches LEFT JOIN ref ON ref.id = fiches.ref_id
        WHERE stage=3 AND (date_commande IS NULL OR TRIM(date_commande)='')
        """
    )
    not_ordered_rows = [
        [
            coalesce_text(row["code_ref"]),
            coalesce_text(row["fn_code"]),
            coalesce_text(row["designation_snap"]),
            coalesce_text(row["revision"]),
            coalesce_text(row["date_retour"]),
        ]
        for row in sorted(repo.cur.fetchall(), key=lambda item: fn_sort_key(item["fn_code"]))
    ]

    repo.cur.execute(
        """
        SELECT code_ref, fn_code, designation_snap, revision, date_retour, date_commande
        FROM fiches LEFT JOIN ref ON ref.id = fiches.ref_id
        WHERE stage=3 AND date_commande IS NOT NULL AND TRIM(date_commande) <> ''
        """
    )
    ordered_rows = [
        [
            coalesce_text(row["code_ref"]),
            coalesce_text(row["fn_code"]),
            coalesce_text(row["designation_snap"]),
            coalesce_text(row["revision"]),
            coalesce_text(row["date_retour"]),
            coalesce_text(row["date_commande"]),
        ]
        for row in sorted(repo.cur.fetchall(), key=lambda item: fn_sort_key(item["fn_code"]))
    ]

    repo.cur.execute(
        """
        SELECT code_ref, fn_code, designation_snap, revision, date_retour, COALESCE(motif, '') AS motif
        FROM fiches LEFT JOIN ref ON ref.id = fiches.ref_id
        WHERE stage=2 AND """ + LAST_SUBMISSION + """
        """
    )
    rejected_rows = [
        [
            coalesce_text(row["code_ref"]),
            coalesce_text(row["fn_code"]),
            coalesce_text(row["designation_snap"]),
            coalesce_text(row["revision"]),
            coalesce_text(row["date_retour"]),
            coalesce_text(row["motif"]),
        ]
        for row in sorted(repo.cur.fetchall(), key=lambda item: fn_sort_key(item["fn_code"]))
    ]

    generic_header = [translator.t("ref_code"), translator.t("designation"), translator.t("remarks")]
    in_progress_header = [
        translator.t("code_ref"),
        translator.t("export_fn_short"),
        translator.t("designation"),
        translator.t("export_rev_short"),
        translator.t("export_sent_short"),
        translator.t("bordereau"),
    ]
    not_ordered_header = [
        translator.t("code_ref"),
        translator.t("export_fn_short"),
        translator.t("designation"),
        translator.t("export_rev_short"),
        translator.t("export_validation_short"),
    ]
    ordered_header = [
        translator.t("code_ref"),
        translator.t("export_fn_short"),
        translator.t("designation"),
        translator.t("export_rev_short"),
        translator.t("export_validation_short"),
        translator.t("export_order_short"),
    ]
    rejected_header = [
        translator.t("code_ref"),
        translator.t("export_fn_short"),
        translator.t("designation"),
        translator.t("export_rev_short"),
        translator.t("return_date"),
        translator.t("reason"),
    ]

    shipped_rows: list[list[str]] = []
    merge_groups: list[tuple[int, int]] = []
    repo.cur.execute(
        """
        SELECT
            f.id,
            r.code_ref,
            f.fn_code,
            f.designation_snap,
            COALESCE(f.container_num, '') AS legacy_container,
            COALESCE(f.navire, '') AS legacy_carrier,
            COALESCE(f.date_expedition, '') AS legacy_departure,
            COALESCE(f.date_eta, '') AS legacy_eta,
            COALESCE(f.date_arrivee_port, '') AS legacy_port,
            COALESCE(f.date_site, '') AS legacy_site
        FROM fiches f LEFT JOIN ref r ON r.id = f.ref_id
        WHERE f.stage=4
        """
    )
    shipped_fiches = sorted(repo.cur.fetchall(), key=lambda row: fn_sort_key(row["fn_code"]))
    for fiche in shipped_fiches:
        fiche_id = int(fiche["id"])
        code_ref = coalesce_text(fiche["code_ref"])
        fn_code = coalesce_text(fiche["fn_code"])
        designation = coalesce_text(fiche["designation_snap"])
        shipment_rows = repo.fetch_shipments(fiche_id)

        if shipment_rows:
            first_row = len(shipped_rows)
            for shipment in shipment_rows:
                container = coalesce_text(shipment["container_num"]) or "-"
                carrier = coalesce_text(shipment["navire"]) or "-"
                departure = coalesce_text(shipment["date_expedition"])
                eta = coalesce_text(shipment["date_eta"])
                port = coalesce_text(shipment["date_arrivee_port"])
                site = coalesce_text(shipment["date_site"])
                shipped_rows.append(
                    [
                        code_ref if len(shipped_rows) == first_row else "",
                        fn_code if len(shipped_rows) == first_row else "",
                        designation if len(shipped_rows) == first_row else "",
                        container,
                        carrier,
                        departure,
                        eta,
                        port,
                        site,
                        _shipment_status(translator, port_date=port, site_date=site),
                    ]
                )
            if len(shipped_rows) - 1 > first_row:
                merge_groups.append((first_row, len(shipped_rows) - 1))
            continue

        legacy_container = coalesce_text(fiche["legacy_container"]) or "-"
        legacy_carrier = coalesce_text(fiche["legacy_carrier"]) or "-"
        legacy_departure = coalesce_text(fiche["legacy_departure"])
        legacy_eta = coalesce_text(fiche["legacy_eta"])
        legacy_port = coalesce_text(fiche["legacy_port"])
        legacy_site = coalesce_text(fiche["legacy_site"])
        if not any([legacy_container != "-", legacy_carrier != "-", legacy_departure, legacy_eta, legacy_port, legacy_site]):
            continue
        shipped_rows.append(
            [
                code_ref,
                fn_code,
                designation,
                legacy_container,
                legacy_carrier,
                legacy_departure,
                legacy_eta,
                legacy_port,
                legacy_site,
                _shipment_status(translator, port_date=legacy_port, site_date=legacy_site),
            ]
        )

    return [
        ExportSheetSpec(
            name=translator.t("sheet_ref"),
            title=translator.t("title_ref"),
            headers=generic_header,
            rows=ref_rows,
            center_columns=(0,),
        ),
        ExportSheetSpec(
            name=translator.t("sheet_not_submitted_export"),
            title=translator.t("title_not_submitted_export"),
            accent=STATUS_ICONS["non"],
            headers=generic_header,
            rows=not_submitted_rows,
            center_columns=(0,),
        ),
        ExportSheetSpec(
            name=translator.t("sheet_in_progress_export"),
            title=translator.t("title_in_progress_export"),
            accent=STATUS_ICONS["encours"],
            headers=in_progress_header,
            rows=in_progress_rows,
            date_columns=(4,),
            center_columns=(0, 1, 3, 4, 5),
        ),
        ExportSheetSpec(
            name=translator.t("sheet_not_ordered_export"),
            title=translator.t("title_not_ordered_export"),
            accent=STATUS_ICONS["non_cde"],
            headers=not_ordered_header,
            rows=not_ordered_rows,
            date_columns=(4,),
            center_columns=(0, 1, 3, 4),
        ),
        ExportSheetSpec(
            name=translator.t("sheet_ordered_export"),
            title=translator.t("title_ordered_export"),
            accent=STATUS_ICONS["cmd"],
            headers=ordered_header,
            rows=ordered_rows,
            date_columns=(4, 5),
            center_columns=(0, 1, 3, 4, 5),
        ),
        ExportSheetSpec(
            name=translator.t("sheet_rejected_export"),
            title=translator.t("title_rejected_export"),
            accent=STATUS_ICONS["rej"],
            headers=rejected_header,
            rows=rejected_rows,
            date_columns=(4,),
            center_columns=(0, 1, 3, 4),
        ),
        ExportSheetSpec(
            name=translator.t("sheet_shipped_export"),
            title=translator.t("title_shipped_export"),
            accent=STATUS_ICONS["exp"],
            headers=[
                translator.t("code_ref"),
                translator.t("export_fn_short"),
                translator.t("designation"),
                translator.t("container"),
                translator.t("export_carrier_short"),
                translator.t("departure"),
                translator.t("eta"),
                translator.t("export_port_short"),
                translator.t("export_site_short"),
                translator.t("export_status_header"),
            ],
            rows=shipped_rows,
            center_columns=(0, 1, 3, 4, 5, 6, 7, 8, 9),
            merge_columns=(0, 1, 2),
            date_columns=(5, 6, 7, 8),
            status_columns=(9,),
            merge_groups=merge_groups,
        ),
    ]


def _iso_date(value: str) -> datetime | None:
    try:
        return datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return None


def _on_one_line(value: str) -> str:
    return " ".join(value.split())


def _status_colors(translator: Translator) -> dict[str, str]:
    return {
        translator.t("export_status_delivered_site"): "#15803D",
        translator.t("export_status_at_port"): "#B45309",
        translator.t("export_status_in_transit"): "#6D28D9",
    }


def _title(translator: Translator, project: str) -> str:
    return translator.t("app_title") + (f" - {project}" if project else "")


def export_to_excel(repo: DossierFlowRepository, path: str, translator: Translator, project: str = "") -> None:
    specs = _build_sheet_specs(repo, translator)

    workbook = xlsxwriter.Workbook(path)
    try:
        workbook.set_properties(
            {
                "title": _title(translator, project),
                "author": translator.t("app_title"),   # nobody's name in a file that is given to others
            }
        )
        base = {"border": 1, "border_color": LINE, "valign": "vcenter"}   # one line for each row: the columns follow the text
        formats: dict[tuple, Any] = {}

        def cell_format(**properties: Any) -> Any:
            key = tuple(sorted(properties.items()))
            if key not in formats:
                formats[key] = workbook.add_format({**base, **properties})
            return formats[key]

        band_fmt = workbook.add_format({"bg_color": BAND})
        status_colors = _status_colors(translator)
        printed_title = _title(translator, project).replace("&", "&&")
        printed_date = f" {datetime.now():%d/%m/%Y}"   # the space ends the size of the font: "&925" would be size 925

        for spec in specs:
            worksheet = workbook.add_worksheet(spec.name[:31])
            if translator.is_rtl():
                worksheet.right_to_left()
            worksheet.set_tab_color(spec.accent)
            worksheet.hide_gridlines(2)
            header_fmt = cell_format(
                bold=True, align="center", bg_color=INK, font_color="white", border_color=INK, bottom=5, bottom_color=spec.accent
            )
            # The logo and the title are for paper: in the sheet, the first row stays that of the headers.
            sheet_title = spec.name.replace("&", "&&")
            worksheet.set_header(f'&L&G&C&"Calibri,Bold"&14&K{INK[1:]}{printed_title} - {sheet_title}&R&9{printed_date}', {"image_left": resource_path(LOGO)})
            worksheet.set_footer("&C&9&P / &N")
            worksheet.set_margins(left=0.4, right=0.4, top=0.9, bottom=0.6)

            worksheet.freeze_panes(1, 0)
            worksheet.repeat_rows(0)
            worksheet.set_landscape()
            worksheet.set_paper(9)
            worksheet.fit_to_pages(1, 0)
            for column_index, header in enumerate(spec.headers):
                worksheet.write_string(0, column_index, header, header_fmt)
            if spec.rows and not spec.merge_groups:  # Excel cannot filter merged rows reliably
                worksheet.autofilter(0, 0, len(spec.rows), len(spec.headers) - 1)

            # Bands follow the rows when they are sorted. Merged rows cannot be sorted: there, one band for each sheet.
            if spec.rows and not spec.merge_groups:
                worksheet.conditional_format(
                    1, 0, len(spec.rows), len(spec.headers) - 1, {"type": "formula", "criteria": "=MOD(ROW(),2)=1", "format": band_fmt}
                )
            merged_rows = {row for start, end in spec.merge_groups for row in range(start, end + 1)}
            following_rows = {row for start, end in spec.merge_groups for row in range(start + 1, end + 1)}
            shades: list[dict[str, Any]] = []
            number = 0
            for row_index in range(len(spec.rows)):
                number += row_index not in following_rows
                shades.append({"bg_color": BAND} if spec.merge_groups and number % 2 == 0 else {})

            for row_index, row in enumerate(spec.rows):
                for column_index, value in enumerate(row):
                    if row_index in merged_rows and column_index in spec.merge_columns:
                        continue
                    look = dict(shades[row_index])
                    if column_index in spec.center_columns:
                        look["align"] = "center"
                    if column_index == 0:
                        look.update(bold=True, font_color=INK)
                    elif column_index in spec.status_columns and value in status_colors:
                        look.update(bold=True, font_color=status_colors[value])
                    day = _iso_date(value) if column_index in spec.date_columns else None
                    if day:
                        worksheet.write_datetime(row_index + 1, column_index, day, cell_format(**look, num_format="dd/mm/yyyy"))
                    else:
                        # write_string: text starting with "=" must never become a formula
                        worksheet.write_string(row_index + 1, column_index, _on_one_line(value), cell_format(**look))

            for start, end in spec.merge_groups:
                for column_index in spec.merge_columns:
                    look = dict(shades[start])
                    if column_index in spec.center_columns:
                        look["align"] = "center"
                    if column_index == 0:
                        look.update(bold=True, font_color=INK)
                    merge_fmt = cell_format(**look)
                    worksheet.merge_range(start + 1, column_index, end + 1, column_index, "", merge_fmt)
                    worksheet.write_string(start + 1, column_index, _on_one_line(spec.rows[start][column_index]), merge_fmt)
            worksheet.autofit()
    finally:
        workbook.close()


def _rgb(color: str) -> RGBColor:
    return RGBColor.from_string(color.lstrip("#").upper())


def _shade(cell: Any, color: str) -> None:
    shade = parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{color.lstrip("#")}"/>')
    properties = cell._element.get_or_add_tcPr()
    alignment = properties.find(qn("w:vAlign"))
    if alignment is None:
        properties.append(shade)
    else:
        alignment.addprevious(shade)


def _table_lines(table: Any, color: str) -> None:
    sides = "".join(
        f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="{color.lstrip("#")}"/>'
        for side in ("top", "left", "bottom", "right", "insideH", "insideV")
    )
    look = table._tbl.tblPr.find(qn("w:tblLook"))   # the order of the elements counts: these come before it
    look.addprevious(parse_xml(f'<w:tblBorders {nsdecls("w")}>{sides}</w:tblBorders>'))
    margins = "".join(f'<w:{side} w:w="{size}" w:type="dxa"/>' for side, size in (("left", 57), ("right", 57)))
    look.addprevious(parse_xml(f'<w:tblCellMar {nsdecls("w")}>{margins}</w:tblCellMar>'))


def _word_layout(spec: ExportSheetSpec, usable: int) -> tuple[list[int], float]:
    """The widths of the columns, and the size of the letters with which each row stays on one line.

    Below 6 points nobody could read it: only a text that long goes to a second line.
    """

    def millimetres(text: str) -> float:   # Calibri 9, bold, and the margins of the cell
        return 3.2 + sum(2.15 if letter.isupper() else 1.75 for letter in text)

    columns = list(zip(*[[_on_one_line(value) for value in row] for row in [spec.headers, *spec.rows]]))
    needs = [Mm(max(map(millimetres, column))) for column in columns]
    room = min(1.0, usable / sum(needs))
    return [int(need * room) for need in needs], max(6.0, int(9 * room * 2) / 2)


def _add_field(paragraph: Any, name: str) -> None:
    paragraph._p.append(parse_xml(f'<w:fldSimple {nsdecls("w")} w:instr="{name}"><w:r><w:t>1</w:t></w:r></w:fldSimple>'))


def _right_to_left(paragraph: Any) -> None:
    properties = paragraph._p.get_or_add_pPr()
    spacing, bidi = properties.find(qn("w:spacing")), OxmlElement("w:bidi")
    if spacing is None:
        properties.append(bidi)
    else:
        spacing.addprevious(bidi)
    for run in paragraph.runs:
        run.font.rtl = True   # otherwise the brackets are turned


def _word_table_title(document: Any, translator: Translator, text: str, accent: str) -> None:
    """The title of a table, on a line of the colour of its state. It never stays alone at the end of a page."""
    title = document.add_heading(text, level=1)
    title.paragraph_format.space_before, title.paragraph_format.space_after = Pt(12), Pt(4)
    title.paragraph_format.keep_with_next = True
    line = parse_xml(f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="12" w:space="2" w:color="{accent.lstrip("#").upper()}"/></w:pBdr>')
    title._p.pPr.find(qn("w:spacing")).addprevious(line)
    font = title.runs[0].font
    font.name, font.size, font.bold, font.cs_bold, font.color.rgb = "Calibri", Pt(14), True, True, _rgb(INK)
    fonts = title.runs[0]._r.rPr.rFonts
    fonts.set(qn("w:cs"), "Calibri")
    size = OxmlElement("w:szCs")   # Arabic letters have their own size
    size.set(qn("w:val"), "28")
    title.runs[0]._r.rPr.find(qn("w:sz")).addnext(size)
    if translator.is_rtl():
        _right_to_left(title)


def _word_page_frame(section: Any, translator: Translator, title: str) -> None:
    """On each page: the logo, the title and the date above, the page number below."""
    usable = section.page_width - section.left_margin - section.right_margin
    top = section.header.add_table(1, 3, usable)
    top.autofit = False
    if translator.is_rtl():
        top.table_direction = WD_TABLE_DIRECTION.RTL
    parts = (Mm(14), usable - Mm(14) - Mm(50), Mm(50))
    for column, cell, width in zip(top.columns, top.rows[0].cells, parts):
        column.width = cell.width = width
        _shade(cell, CREAM)   # the icon is black and cream: it needs a light ground
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    logo, name, day = (cell.paragraphs[0] for cell in top.rows[0].cells)
    logo.alignment = WD_ALIGN_PARAGRAPH.CENTER
    logo.add_run().add_picture(resource_path(LOGO), height=Mm(9))
    run = name.add_run(title)
    run.font.size, run.font.bold, run.font.color.rgb = Pt(15), True, _rgb(INK)
    day.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = day.add_run(f"{datetime.now():%d/%m/%Y %H:%M}")
    run.font.color.rgb = _rgb(INK)
    section.header.paragraphs[0]._p.getparent().remove(section.header.paragraphs[0]._p)
    section.header.add_paragraph().paragraph_format.line_spacing = Pt(4)   # Word wants a paragraph after a table

    bottom = section.footer.paragraphs[0]
    bottom.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _add_field(bottom, "PAGE")
    bottom.add_run(" / ")
    _add_field(bottom, "NUMPAGES")


def export_to_word(repo: DossierFlowRepository, path: str, translator: Translator, project: str = "") -> None:
    document = Document()
    document.core_properties.author = document.core_properties.last_modified_by = translator.t("app_title")
    document.core_properties.comments = ""
    document.core_properties.title = _title(translator, project)

    section = document.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = Mm(297), Mm(210)
    section.left_margin = section.right_margin = Mm(12)
    section.top_margin, section.bottom_margin = Mm(24), Mm(14)
    section.header_distance = section.footer_distance = Mm(7)

    normal_style = document.styles["Normal"]
    normal_style.font.name = "Calibri"
    normal_style.font.size = Pt(9)
    normal_style.paragraph_format.space_after = Pt(0)
    heading_fonts = document.styles["Heading 1"].element.rPr.rFonts
    for name in [name for name in heading_fonts.attrib if name.endswith("Theme")]:   # they would win over Calibri
        del heading_fonts.attrib[name]
    _word_page_frame(section, translator, _title(translator, project))
    status_colors = _status_colors(translator)

    for spec in _build_sheet_specs(repo, translator):
        _word_table_title(document, translator, f"{spec.title} ({len(spec.rows)})", spec.accent)

        if not spec.rows:
            empty = document.add_paragraph(translator.t("no_items"))
            if translator.is_rtl():
                _right_to_left(empty)
            continue

        table = document.add_table(rows=len(spec.rows) + 1, cols=len(spec.headers))
        _table_lines(table, LINE)
        table.autofit = False
        if translator.is_rtl():
            table.table_direction = WD_TABLE_DIRECTION.RTL
        header_row = table.rows[0]
        header_row._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))  # repeat on each page

        usable = section.page_width - section.left_margin - section.right_margin
        widths, size = _word_layout(spec, usable)
        for column, width in zip(table.columns, widths):
            column.width = width

        display_rows = [spec.headers] + [
            [date_db_to_display(value) if index in spec.date_columns else _on_one_line(value) for index, value in enumerate(row)]
            for row in spec.rows
        ]
        for row_index, (table_row, values) in enumerate(zip(table.rows, display_rows)):
            table_row._tr.get_or_add_trPr().insert(0, OxmlElement("w:cantSplit"))
            for column_index, (cell, value, width) in enumerate(zip(table_row.cells, values, widths)):
                cell.width = width
                cell.text = value
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                paragraph = cell.paragraphs[0]
                if not value:
                    paragraph.paragraph_format.line_spacing = Pt(size)   # an empty cell never makes its row taller
                font = paragraph.runs[0].font if paragraph.runs else None
                if row_index == 0 or column_index in spec.center_columns:
                    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                if row_index == 0:
                    _shade(cell, INK)
                elif row_index % 2 == 0:
                    _shade(cell, BAND)
                if font is None:
                    continue
                font.size = Pt(size)
                if row_index == 0:
                    font.bold, font.color.rgb = True, RGBColor(255, 255, 255)
                elif column_index == 0:
                    font.bold, font.color.rgb = True, _rgb(INK)
                elif column_index in spec.status_columns and value in status_colors:
                    font.bold, font.color.rgb = True, _rgb(status_colors[value])
    document.save(path)
