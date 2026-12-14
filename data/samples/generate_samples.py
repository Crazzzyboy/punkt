"""Rebuild public synthetic fixtures. Never use real personal information.

Run from the repository root: python data/samples/generate_samples.py
Requires the same local parsing dependencies as the application.
"""
from pathlib import Path
import hashlib
import html
import json
import sys

from docx import Document
from docx.shared import Pt
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
import pypdfium2 as pdfium

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from app.parsing import _find_font

EMPLOYMENT = """ТРУДОВОЙ ДОГОВОР № DEMO-01
Синтетический учебный пример. Имена и организации вымышлены. Не является готовым юридическим шаблоном.

1.1. Работодатель — ООО «Демонстрационный работодатель», работник — Алексеев Алексей Алексеевич.
1.2. Работник принимается на должность аналитика данных. Трудовая функция: подготовка аналитических отчётов и проверка качества данных.
1.3. Место работы: офис работодателя в городе Примерске. Дистанционная работа допускается по отдельному соглашению.
2.1. Дата начала работы: 01.11.2026. Договор заключён на неопределённый срок.
2.2. Испытательный срок составляет 6 месяцев.
2.3. Режим работы: пятидневная рабочая неделя, 40 часов в неделю; выходные — суббота и воскресенье.
3.1. Ежемесячный оклад работника составляет 120 000 рублей до удержания НДФЛ.
3.2. Работнику может выплачиваться премия до 60 000 рублей в месяц при достижении KPI по усмотрению работодателя. Выплата премии не гарантируется.
3.3. Премия рассчитывается согласно Положению о премировании (Приложение № 1). Приложение № 1 к представленному договору не приложено.
3.4. Заработная плата выплачивается 10-го и 25-го числа каждого месяца.
4.1. Работодатель вправе в одностороннем порядке изменить условия премирования, уведомив работника за 3 календарных дня.
4.2. Работник обязан соблюдать правила внутреннего трудового распорядка, предоставлять отчёты и сохранять конфиденциальность служебных сведений.
5.1. Стороны несут ответственность в соответствии с трудовым законодательством Российской Федерации.
6.1. Расторжение трудового договора осуществляется по основаниям и в порядке, предусмотренным трудовым законодательством Российской Федерации.
7.1. Споры рассматриваются компетентным судом в установленном законом порядке.
"""

SERVICES = """ДОГОВОР ВОЗМЕЗДНОГО ОКАЗАНИЯ УСЛУГ № DEMO-02
Синтетический учебный пример. Организации вымышлены. Не является готовым юридическим шаблоном.

1.1. Заказчик — ООО «Пример заказчика», Исполнитель — ООО «Пример исполнителя».
1.2. Предмет договора: Исполнитель обязуется разработать аналитический отчёт о работе интернет-магазина и передать Заказчику отчёт в формате PDF.
2.1. Цена договора составляет 180 000 рублей. НДС не облагается.
2.2. Заказчик перечисляет предоплату 90 000 рублей в течение 5 рабочих дней после подписания; остаток 90 000 рублей — в течение 5 рабочих дней после подписания акта.
3.1. Начало оказания услуг: 01.11.2026. Срок передачи результата: 30.11.2026.
3.2. Заказчик обязан предоставить исходные данные в течение 3 рабочих дней; Исполнитель обязан передать отчёт и ответить на замечания в течение 5 рабочих дней.
4.1. За просрочку оплаты Заказчик уплачивает неустойку 0,5% от суммы задолженности за каждый день просрочки.
4.2. За просрочку оказания услуг Исполнитель уплачивает неустойку 0,1% от стоимости неоказанных услуг за каждый день просрочки.
5.1. Исполнитель вправе в одностороннем порядке отказаться от исполнения договора, уведомив Заказчика за 3 календарных дня. Возврат неотработанного аванса производится в течение 30 календарных дней.
5.2. Заказчик вправе отказаться от исполнения договора при оплате фактически оказанных услуг и согласованных документально подтверждённых расходов Исполнителя.
6.1. Договор действует до 31.12.2026 и автоматически продлевается на каждый следующий календарный год, если ни одна из сторон не заявит об отказе за 30 дней до окончания срока.
7.1. Споры передаются в арбитражный суд по месту нахождения Исполнителя после претензионного срока 30 календарных дней.
"""

def make_formats(name, text):
    directory = ROOT / "data" / "samples"
    (directory / f"{name}.txt").write_text(text, encoding="utf-8")
    document = Document()
    document.styles["Normal"].font.name = "Arial"
    document.styles["Normal"].font.size = Pt(11)
    for line in text.splitlines():
        if line.strip():
            document.add_paragraph(line)
    document.core_properties.title = f"Синтетический пример: {name}"
    document.core_properties.author = "Пункт — учебный проект"
    document.save(directory / f"{name}.docx")
    font = "PunktFixture"
    pdfmetrics.registerFont(TTFont(font, _find_font()))
    style = ParagraphStyle("Contract", fontName=font, fontSize=10, leading=15, spaceAfter=9, textColor=colors.HexColor("#17212c"))
    story = [Paragraph(html.escape(line), style) for line in text.splitlines() if line.strip()]
    doc = SimpleDocTemplate(str(directory / f"{name}.pdf"), pagesize=(595.276, 841.89), leftMargin=48, rightMargin=48, topMargin=42, bottomMargin=42, title=f"Синтетический пример: {name}", author="Пункт — учебный проект", invariant=1)
    doc.build(story)


def main():
    sample_dir = ROOT / "data" / "samples"
    sample_dir.mkdir(parents=True, exist_ok=True)
    make_formats("employment", EMPLOYMENT)
    make_formats("services", SERVICES)
    with pdfium.PdfDocument(sample_dir / "employment.pdf") as pdf:
        bitmap = pdf[0].render(scale=2)
        image = bitmap.to_pil().convert("RGB")
        image.save(sample_dir / "employment_scan.png")
        image.save(sample_dir / "employment_scan.pdf", "PDF", resolution=144)
        image.close()
        bitmap.close()
    manifest = {
        "created_at": "2026-10-22", "origin": "Authored specifically for this project by an AI assistant; no real contracts or personal data", "synthetic": True,
        "license": "MIT for authored synthetic fixture text and annotations; format libraries and embedded fonts retain their own licenses", "legal_review": "none; not legal templates", "annotation_method": "Single AI-authored expected labels, manually expressed; not independent human/legal review", "evaluation_limitations": "10 synthetic scenario cases; dev/test families differ, but all cases are visible to implementers. This is a regression/smoke evaluation, not an independent held-out quality claim. OCR variants derive only from employment_demo dev family; no real-world corpus has been evaluated.",
        "files": [{"path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "source_family": "employment_demo" if path.name.startswith("employment") else "services_demo", "derivative": path.suffix != ".txt"} for path in sorted(sample_dir.iterdir()) if path.suffix in {".txt", ".docx", ".pdf", ".png"}],
        "scan_note": "employment_scan contains only the first page of the synthetic employment PDF. Its purpose is OCR format coverage, not full-contract extraction accuracy."
    }
    (sample_dir / "provenance.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
