from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime

import xlsxwriter
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_DIRECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls
from docx.shared import Mm, Pt, RGBColor

from .database import DossierFlowRepository
from .drive_update import contact_details
from .i18n import Translator
from .utils import coalesce_text, date_db_to_display, fn_sort_key, natural_key


DEVELOPER_NAME = "Soheyb Aouadi"


@dataclass
class ExportSheetSpec:
    name: str
    headers: list[str]
    rows: list[list[str]]
    widths: list[float]
    header_bg: str = "#011F3A"
    center_columns: tuple[int, ...] = ()
    merge_columns: tuple[int, ...] = ()
    date_columns: tuple[int, ...] = ()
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
        WHERE stage=2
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
            headers=generic_header,
            rows=ref_rows,
            widths=[10, 92, 24],
            center_columns=(0,),
        ),
        ExportSheetSpec(
            name=translator.t("sheet_not_submitted_export"),
            headers=generic_header,
            rows=not_submitted_rows,
            widths=[10, 92, 24],
            center_columns=(0,),
        ),
        ExportSheetSpec(
            name=translator.t("sheet_in_progress_export"),
            headers=in_progress_header,
            rows=in_progress_rows,
            widths=[10, 7, 48, 8, 13, 16],
            date_columns=(4,),
            center_columns=(0, 1, 3, 4, 5),
        ),
        ExportSheetSpec(
            name=translator.t("sheet_not_ordered_export"),
            headers=not_ordered_header,
            rows=not_ordered_rows,
            widths=[10, 7, 48, 8, 13],
            date_columns=(4,),
            center_columns=(0, 1, 3, 4),
        ),
        ExportSheetSpec(
            name=translator.t("sheet_ordered_export"),
            headers=ordered_header,
            rows=ordered_rows,
            widths=[10, 7, 48, 8, 13, 13],
            date_columns=(4, 5),
            center_columns=(0, 1, 3, 4, 5),
        ),
        ExportSheetSpec(
            name=translator.t("sheet_rejected_export"),
            headers=rejected_header,
            rows=rejected_rows,
            widths=[10, 7, 48, 8, 13, 30],
            date_columns=(4,),
            center_columns=(0, 1, 3, 4),
        ),
        ExportSheetSpec(
            name=translator.t("sheet_shipped_export"),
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
            widths=[10, 9, 41, 19, 16, 13, 13, 13, 13, 23],
            header_bg="#4472C4",
            center_columns=(0, 1, 3, 4, 5, 6, 7, 8, 9),
            merge_columns=(0, 1, 2),
            date_columns=(5, 6, 7, 8),
            merge_groups=merge_groups,
        ),
    ]


def _iso_date(value: str) -> datetime | None:
    try:
        return datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return None


def _row_height(spec: ExportSheetSpec, row: list[str]) -> int:
    lines = max((math.ceil(len(value) / width) for value, width in zip(row, spec.widths)), default=1)
    return 16 * max(1, lines)


def _title(translator: Translator, project: str) -> str:
    return translator.t("app_title") + (f" - {project}" if project else "")


def export_to_excel(repo: DossierFlowRepository, path: str, translator: Translator, project: str = "") -> None:
    specs = _build_sheet_specs(repo, translator)

    workbook = xlsxwriter.Workbook(path)
    try:
        workbook.set_properties(
            {
                "title": _title(translator, project),
                "author": DEVELOPER_NAME,
                "company": "Oudex",
            }
        )
        base = {"border": 1, "valign": "vcenter", "text_wrap": True}
        text_fmt = workbook.add_format(base)
        center_fmt = workbook.add_format({**base, "align": "center"})
        date_fmt = workbook.add_format({**base, "align": "center", "num_format": "dd/mm/yyyy"})

        for spec in specs:
            worksheet = workbook.add_worksheet(spec.name[:31])
            if translator.is_rtl():
                worksheet.right_to_left()
            header_fmt = workbook.add_format(
                {**base, "bold": True, "align": "center", "bg_color": spec.header_bg, "font_color": "white"}
            )

            worksheet.freeze_panes(1, 0)
            worksheet.repeat_rows(0)
            worksheet.set_landscape()
            worksheet.set_paper(9)
            worksheet.fit_to_pages(1, 0)
            worksheet.set_row(0, 30)
            for column_index, header in enumerate(spec.headers):
                worksheet.write_string(0, column_index, header, header_fmt)
                worksheet.set_column(column_index, column_index, spec.widths[column_index])
            if spec.rows and not spec.merge_groups:  # Excel cannot filter merged rows reliably
                worksheet.autofilter(0, 0, len(spec.rows), len(spec.headers) - 1)

            merged_rows = {row for start, end in spec.merge_groups for row in range(start, end + 1)}
            for row_index, row in enumerate(spec.rows):
                worksheet.set_row(row_index + 1, _row_height(spec, row))
                for column_index, value in enumerate(row):
                    if row_index in merged_rows and column_index in spec.merge_columns:
                        continue
                    day = _iso_date(value) if column_index in spec.date_columns else None
                    if day:
                        worksheet.write_datetime(row_index + 1, column_index, day, date_fmt)
                    else:
                        # write_string: text starting with "=" must never become a formula
                        cell_fmt = center_fmt if column_index in spec.center_columns else text_fmt
                        worksheet.write_string(row_index + 1, column_index, value, cell_fmt)

            for start, end in spec.merge_groups:
                for column_index in spec.merge_columns:
                    merge_fmt = center_fmt if column_index in spec.center_columns else text_fmt
                    worksheet.merge_range(start + 1, column_index, end + 1, column_index, "", merge_fmt)
                    worksheet.write_string(start + 1, column_index, spec.rows[start][column_index], merge_fmt)
    finally:
        workbook.close()


def export_to_word(repo: DossierFlowRepository, path: str, translator: Translator, project: str = "") -> None:
    document = Document()
    document.core_properties.author = DEVELOPER_NAME
    document.core_properties.last_modified_by = DEVELOPER_NAME
    document.core_properties.title = _title(translator, project)

    section = document.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = Mm(297), Mm(210)
    section.left_margin = section.right_margin = Mm(15)

    normal_style = document.styles["Normal"]
    normal_style.font.name = "Calibri"
    normal_style.font.size = Pt(10)

    heading = document.add_heading(_title(translator, project), 0)
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    heading.runs[0].font.color.rgb = RGBColor(15, 31, 58)

    subtitle = document.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle.add_run(f"{translator.t('generated_on')}: {datetime.now():%d/%m/%Y %H:%M}").italic = True

    credit = document.add_paragraph()
    credit.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    email = contact_details()["email"]   # only in the edition of an organisation
    credit.add_run("  |  ".join(filter(None, (translator.t("developer_credit"), email))))

    for spec in _build_sheet_specs(repo, translator):
        document.add_page_break()
        section_heading = document.add_heading(spec.name, level=1)
        section_heading.runs[0].font.color.rgb = RGBColor(68, 114, 196)

        if not spec.rows:
            document.add_paragraph(translator.t("no_items"))
            continue

        table = document.add_table(rows=len(spec.rows) + 1, cols=len(spec.headers))
        table.style = "Table Grid"
        table.autofit = False
        if translator.is_rtl():
            table.table_direction = WD_TABLE_DIRECTION.RTL
        header_row = table.rows[0]
        header_row._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))  # repeat on each page

        usable = section.page_width - section.left_margin - section.right_margin
        widths = [int(usable * width / sum(spec.widths)) for width in spec.widths]
        for column, width in zip(table.columns, widths):
            column.width = width

        display_rows = [spec.headers] + [
            [date_db_to_display(value) if index in spec.date_columns else value for index, value in enumerate(row)]
            for row in spec.rows
        ]
        for row_index, (table_row, values) in enumerate(zip(table.rows, display_rows)):
            for cell, value, width in zip(table_row.cells, values, widths):
                cell.width = width
                cell.text = value
                if row_index == 0:
                    shading = parse_xml(r'<w:shd {} w:fill="DCEAFB"/>'.format(nsdecls("w")))
                    cell._element.get_or_add_tcPr().append(shading)
                    cell.paragraphs[0].runs[0].font.bold = True

    document.save(path)
