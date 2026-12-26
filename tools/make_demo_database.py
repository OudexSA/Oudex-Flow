"""Make a database of invented data, for the pictures and for trying the program.

usage: python tools/make_demo_database.py FOLDER [ar|fr|en]
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from oudex_dossierflow.constants import DB_FILENAME  # noqa: E402
from oudex_dossierflow.database import DossierFlowRepository  # noqa: E402

# code, stage, English, French, Arabic
ARTICLES = (
    ("101", "delivered", "Cold room door 1.2 x 2.2 m", "Porte de chambre froide 1,2 x 2,2 m", "باب غرفة تبريد 1.2 × 2.2 م"),
    ("102", "delivered", "Evaporator, 12 kW", "Évaporateur 12 kW", "مبخّر 12 كيلوواط"),
    ("103", "transit", "Sandwich panel, 100 mm", "Panneau sandwich 100 mm", "لوح معزول 100 مم"),
    ("104", "late", "Screw compressor", "Compresseur à vis", "ضاغط لولبي"),
    ("105", "ordered", "Dock leveller", "Niveleur de quai", "منصة تسوية الرصيف"),
    ("106", "ordered", "Generator set, 250 kVA", "Groupe électrogène 250 kVA", "مولد كهربائي 250 ك.ف.أ"),
    ("107", "approved", "Pallet truck, 2.5 t", "Transpalette 2,5 t", "رافعة منصات 2.5 طن"),
    ("108", "approved", "Fire hose reel", "Robinet d'incendie armé", "بكرة خرطوم حريق"),
    ("201", "progress", "Industrial scale, 3 t", "Balance industrielle 3 t", "ميزان صناعي 3 طن"),
    ("202", "progress", "LED floodlight, 150 W", "Projecteur LED 150 W", "كشاف LED بقدرة 150 واط"),
    ("203", "rejected", "Sectional door", "Porte sectionnelle", "باب مقطعي"),
    ("204", "resubmitted", "Water treatment unit", "Unité de traitement d'eau", "وحدة معالجة المياه"),
    ("301", "new", "Washbasin with foot control", "Lave-mains à commande au genou", "مغسلة بتحكم بالقدم"),
    ("302", "new", "Office workstation", "Poste de travail de bureau", "مكتب عمل"),
    ("303", "new", "Air curtain", "Rideau d'air", "ستارة هوائية"),
)
REASONS = ("Fire rating missing", "Classement au feu manquant", "تصنيف مقاومة الحريق غير مذكور")

RESERVATIONS = ("Send the noise test report", "Fournir le rapport d'essai acoustique", "إرسال تقرير اختبار الضجيج")


def fill(repo: DossierFlowRepository, language: str = "en", today: date | None = None) -> None:
    today = today or date.today()
    column = ("en", "fr", "ar").index(language)

    def day(offset: int) -> str:
        return (today + timedelta(days=offset)).isoformat()

    for number, (code, stage, *names) in enumerate(ARTICLES, 1):
        name = names[column]
        ref_id = repo.save_ref(code, name)
        if stage == "new":
            continue
        fiche_id = repo.create_fiche(f"FN{number:02d}", ref_id, name, "01", day(-120 + 6 * number), f"BE-{100 + number}")
        if stage == "progress":
            continue
        if stage in {"rejected", "resubmitted"}:
            repo.save_status_update(fiche_id, "01", "rejected_c", day(-20), REASONS[column], None, True)
            if stage == "resubmitted":
                repo.resubmit_rejected_fiche(fiche_id, "02", day(-9), "BE-140")
            continue
        reserved = stage == "late"
        repo.save_status_update(
            fiche_id, "01", "approved_b" if reserved else "approved_a", day(-60), RESERVATIONS[column] if reserved else "",
            None if stage == "approved" else day(-50), False,
        )
        if stage == "delivered":
            repo.save_shipment(fiche_id, None, f"MSCU40{number}118", "MSC", day(-45), day(-15), day(-14), day(-8), "")
        elif stage == "transit":
            repo.save_shipment(fiche_id, None, "CMAU7204416", "CMA CGM", day(-32), day(-6), day(-6), day(-2), "")
            repo.save_shipment(fiche_id, None, "CMAU7204422", "CMA CGM", day(-12), day(16), None, None, "")
        elif stage == "late":
            repo.save_shipment(fiche_id, None, "HLXU3309275", "Hapag-Lloyd", day(-40), day(-6), None, None, "")


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / DB_FILENAME
    if target.exists():
        raise SystemExit(f"{target} already exists.")
    repo = DossierFlowRepository(str(target))
    fill(repo, sys.argv[2] if len(sys.argv) > 2 else "en")
    repo.close()
    print(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
