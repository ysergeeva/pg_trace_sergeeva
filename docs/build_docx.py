"""Generate GOST and MIREA compliant coursework explanatory note (.docx)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
OUT_DOCS = ROOT / "docs" / "Пояснительная_записка_PgTrace.docx"
OUT_ROOT = ROOT / "Пояснительная_записка_PgTrace.docx"
METRICS = json.loads((ROOT / "docs" / "real_run_metrics.json").read_text(encoding="utf-8"))


def set_cell_shading(cell, fill_hex: str) -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def add_page_number_to_footer(section) -> None:
    section.different_first_page_header_footer = True
    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.first_line_indent = Cm(0)
    run = p.add_run()
    run.font.name = "Times New Roman"
    run.font.size = Pt(14)
    fld1 = parse_xml(r'<w:fldChar %s w:fldCharType="begin"/>' % nsdecls("w"))
    instr = parse_xml(r'<w:instrText %s xml:space="preserve"> PAGE </w:instrText>' % nsdecls("w"))
    fld2 = parse_xml(r'<w:fldChar %s w:fldCharType="separate"/>' % nsdecls("w"))
    fld3 = parse_xml(r'<w:fldChar %s w:fldCharType="end"/>' % nsdecls("w"))
    run._r.append(fld1)
    run._r.append(instr)
    run._r.append(fld2)
    run._r.append(fld3)


def configure_document() -> Document:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.top_margin = Cm(2.0)
    sec.bottom_margin = Cm(2.0)
    sec.left_margin = Cm(3.0)
    sec.right_margin = Cm(1.0)
    add_page_number_to_footer(sec)

    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(14)
    normal.font.color.rgb = RGBColor(0, 0, 0)
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.first_line_indent = Cm(1.25)
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    return doc


def add_p(doc: Document, text: str, bold: bool = False, align=WD_ALIGN_PARAGRAPH.JUSTIFY,
          indent: float = 1.25, space_after: float = 0, space_before: float = 0,
          size: int = 14, italic: bool = False):
    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.first_line_indent = Cm(indent)
    p.paragraph_format.line_spacing = 1.5
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.space_before = Pt(space_before)
    r = p.add_run(text)
    r.font.name = "Times New Roman"
    r.font.size = Pt(size)
    r.bold = bold
    r.italic = italic
    return p


def add_bullet(doc: Document, text: str) -> None:
    add_p(doc, f"- {text}")


_BOOKMARK_ID = 1


def _add_bookmark(paragraph, name: str) -> None:
    global _BOOKMARK_ID
    bid = str(_BOOKMARK_ID)
    _BOOKMARK_ID += 1
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), bid)
    start.set(qn("w:name"), name)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), bid)
    paragraph._p.insert(0, start)
    paragraph._p.append(end)


def _add_pageref(paragraph, bm_name: str, fallback: str = "") -> None:
    run = paragraph.add_run()
    run.font.name = "Times New Roman"
    run.font.size = Pt(14)
    fld1 = parse_xml(r'<w:fldChar %s w:fldCharType="begin"/>' % nsdecls("w"))
    instr = parse_xml(r'<w:instrText %s xml:space="preserve"> PAGEREF %s \h </w:instrText>' % (nsdecls("w"), bm_name))
    fld2 = parse_xml(r'<w:fldChar %s w:fldCharType="separate"/>' % nsdecls("w"))
    fld3 = parse_xml(r'<w:fldChar %s w:fldCharType="end"/>' % nsdecls("w"))
    run._r.append(fld1)
    run._r.append(instr)
    run._r.append(fld2)
    if fallback:
        t = OxmlElement("w:t")
        t.text = fallback
        run._r.append(t)
    run._r.append(fld3)


def add_chapter(doc: Document, title: str, new_page: bool = True, bm_name: str | None = None) -> None:
    if new_page:
        doc.add_page_break()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.first_line_indent = Cm(0)
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(12)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(title.rstrip(".").upper())
    r.font.name = "Times New Roman"
    r.font.size = Pt(14)
    r.bold = True
    if bm_name:
        _add_bookmark(p, bm_name)


def add_section(doc: Document, title: str, bm_name: str | None = None) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.first_line_indent = Cm(0)
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(8)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(title.rstrip(".").upper())
    r.font.name = "Times New Roman"
    r.font.size = Pt(14)
    r.bold = True
    if bm_name:
        _add_bookmark(p, bm_name)


def add_subhead(doc: Document, title: str) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.first_line_indent = Cm(1.25)
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(title.rstrip("."))
    r.font.name = "Times New Roman"
    r.font.size = Pt(14)
    r.bold = True


def add_code_listing(doc: Document, code: str, caption: str) -> None:
    tbl = doc.add_table(rows=1, cols=1)
    tbl.autofit = False
    cell = tbl.cell(0, 0)
    cell.width = Cm(16.8)
    set_cell_shading(cell, "F5F7FA")
    tcPr = cell._tc.get_or_add_tcPr()
    borders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        '<w:top w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:left w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:right w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '</w:tcBorders>'
    )
    tcPr.append(borders)
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.first_line_indent = Cm(0)
    p.paragraph_format.line_spacing = 1.15
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(3)
    r = p.add_run(code.strip())
    r.font.name = "Courier New"
    r.font.size = Pt(9.5)

    add_p(doc, caption.rstrip("."), align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_before=4, space_after=8, size=12)


def add_figure(doc: Document, img_path: Path, caption: str, width_cm: float = 15.8) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.first_line_indent = Cm(0)
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(str(img_path), width=Cm(width_cm))
    add_p(doc, caption.rstrip("."), align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, space_after=10, size=12)


def add_table_styled(doc: Document, headers: list[str], rows: list[list[str]], caption: str) -> None:
    add_p(doc, caption.rstrip("."), align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_before=8, space_after=4, size=14)
    tbl = doc.add_table(rows=len(rows) + 1, cols=len(headers))
    tbl.style = "Table Grid"
    for j, h in enumerate(headers):
        c = tbl.cell(0, j)
        set_cell_shading(c, "E2E8F0")
        p = c.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.line_spacing = 1.15
        r = p.add_run(h)
        r.font.name = "Times New Roman"
        r.font.size = Pt(11.5)
        r.bold = True

    for i, row in enumerate(rows, start=1):
        for j, val in enumerate(row):
            c = tbl.cell(i, j)
            p = c.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.first_line_indent = Cm(0)
            p.paragraph_format.line_spacing = 1.15
            r = p.add_run(val)
            r.font.name = "Times New Roman"
            r.font.size = Pt(11)
    add_p(doc, "", indent=0, space_after=6, size=10)


def build_title_and_task(doc: Document) -> None:
    # Page 1: Title page
    add_p(doc, "МИНОБРНАУКИ РОССИИ", align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, size=13)
    add_p(doc, "Федеральное государственное бюджетное образовательное учреждение высшего образования",
          align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, size=12)
    add_p(doc, "«МИРЭА - Российский технологический университет»",
          align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, bold=True, size=14)
    add_p(doc, "РТУ МИРЭА", align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, bold=True, space_after=14, size=14)

    add_p(doc, "Институт ИКБ   направление 09.03.02 «Информационные системы и технологии»",
          align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_after=6, size=13)
    add_p(doc, "Кафедра КБ-14 «Цифровые технологии обработки данных»",
          align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_after=6, size=13)
    add_p(doc, "Дисциплина «Программные средства манипулирования данными»",
          align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_after=18, size=13)

    add_p(doc, "ПОЯСНИТЕЛЬНАЯ ЗАПИСКА", align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, bold=True, size=14)
    add_p(doc, "к курсовой работе (проекту) на тему:", align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, bold=True, space_after=6, size=14)
    add_p(doc, "Трассировка и профилирование медленных запросов (auto_explain, pg_stat_statements) с автоматическими рекомендациями",
          align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, bold=True, space_after=24, size=14)

    add_p(doc, "Студент     Сергеева _____________________________________",
          align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_after=10, size=13)
    add_p(doc, "Группа      ______________________________________________",
          align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_after=10, size=13)
    add_p(doc, "Работа защищена на оценку ___________________________________",
          align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_after=14, size=13)
    add_p(doc, "Руководитель работы     Котилевец И.Д.   ______________________",
          align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_after=10, size=13)
    add_p(doc, "Члены комиссии          _____________________________________",
          align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_after=36, size=13)

    add_p(doc, "Москва 2026 г.", align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, size=13)

    # Page 2: Assignment sheet
    doc.add_page_break()
    add_p(doc, "МИНОБРНАУКИ РОССИИ", align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, size=13)
    add_p(doc, "Федеральное государственное бюджетное образовательное учреждение высшего образования",
          align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, size=12)
    add_p(doc, "«МИРЭА - Российский технологический университет»",
          align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, bold=True, size=14)
    add_p(doc, "РТУ МИРЭА", align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, bold=True, space_after=12, size=14)

    add_p(doc, "Институт ИКБ   направление 09.03.02 «Информационные системы и технологии»",
          align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_after=4, size=13)
    add_p(doc, "Кафедра КБ-14 «Цифровые технологии обработки данных»",
          align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_after=4, size=13)
    add_p(doc, "Дисциплина «Программные средства манипулирования данными»",
          align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_after=14, size=13)

    add_p(doc, "ЗАДАНИЕ НА КУРСОВУЮ РАБОТУ", align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, bold=True, space_after=10, size=14)
    add_p(doc, "Студент: 3 курса, группа: ________________, Сергеева ______________",
          align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_after=8, size=13)
    add_p(doc, "1 Тема: Трассировка и профилирование медленных запросов (auto_explain, pg_stat_statements) с автоматическими рекомендациями",
          align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_after=6, size=13)
    add_p(doc, "2 Срок представления проекта (работы) к защите ________________ 2026 г.",
          align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_after=6, size=13)
    add_p(doc, "3 Исходные данные для разработки: документация СУБД PostgreSQL 16 (модули auto_explain, pg_stat_statements), принципы построения планов выполнения SQL-запросов, Python, Flask, HTML5, Docker Compose.",
          align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_after=6, size=13)
    add_p(doc, "4 Содержание пояснительной записки:", align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_after=2, size=13)
    for item in [
        "Задание",
        "Содержание",
        "Введение",
        "Глава 1. Анализ предметной области",
        "Глава 2. Архитектура системы",
        "Глава 3. Реализация системы",
        "Заключение",
        "Список использованных источников",
    ]:
        add_p(doc, f"    {item}", align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_after=2, size=13)

    add_p(doc, "Руководитель работы     Котилевец И.Д.   ______________________",
          align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_before=18, space_after=10, size=13)
    add_p(doc, "Задание принял к исполнению   Сергеева _______________________",
          align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, space_after=24, size=13)
    add_p(doc, "Москва 2026 г.", align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, size=13)


def build_toc(doc: Document) -> None:
    add_chapter(doc, "СОДЕРЖАНИЕ", new_page=True)
    toc_entries = [
        ("ВВЕДЕНИЕ", "bm_intro", "4"),
        ("ГЛАВА 1. АНАЛИЗ ПРЕДМЕТНОЙ ОБЛАСТИ", "bm_ch1", "5"),
        ("    1.1. Общая характеристика и сравнение аналогов", "bm_s11", "5"),
        ("    1.2. Задачи системы и требования", "bm_s12", "7"),
        ("ГЛАВА 2. АРХИТЕКТУРА СИСТЕМЫ", "bm_ch2", "9"),
        ("    2.1. Общая архитектурная модель", "bm_s21", "9"),
        ("    2.2. Механизм трассировки и профилирования", "bm_s22", "10"),
        ("    2.3. Модель анализа планов и генерации рекомендаций", "bm_s23", "11"),
        ("    2.4. Хранение данных и модель безопасности", "bm_s24", "13"),
        ("ГЛАВА 3. РЕАЛИЗАЦИЯ СИСТЕМЫ", "bm_ch3", "14"),
        ("    3.1. Технологический стек", "bm_s31", "14"),
        ("    3.2. Конфигурация PostgreSQL, сбор статистики и парсинг", "bm_s32", "15"),
        ("    3.3. Реализация движка анализа и верификации", "bm_s33", "17"),
        ("    3.4. Пользовательский интерфейс и визуализация планов", "bm_s34", "18"),
        ("    3.5. Экспериментальное тестирование и оценка эффективности", "bm_s35", "22"),
        ("    3.6. Деплой, мониторинг и перспективы развития", "bm_s36", "24"),
        ("ЗАКЛЮЧЕНИЕ", "bm_conc", "25"),
        ("СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ", "bm_refs", "26"),
    ]
    for title, bm, pg in toc_entries:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.line_spacing = 1.5
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.tab_stops.add_tab_stop(Cm(16.8), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        r = p.add_run(title + "\t")
        r.font.name = "Times New Roman"
        r.font.size = Pt(14)
        r.bold = not title.startswith("    ")
        _add_pageref(p, bm, fallback=pg)


def build_body(doc: Document) -> None:
    # ВВЕДЕНИЕ
    add_chapter(doc, "ВВЕДЕНИЕ", new_page=True, bm_name="bm_intro")
    add_p(doc, "По мере увеличения объема данных в реляционных базах данных даже небольшие просчеты в структуре таблиц, отсутствии индексов или устаревшей статистике планировщика заметно замедляют работу приложения. Запросы начинают считывать лишние страницы с диска, сортировки перестают помещаться в оперативную память, а время отклика сервиса возрастает. По этой причине на практике важно не просто фиксировать факт падения скорости СУБД PostgreSQL [1], но и быстро находить конкретный запрос и причину его замедления.")
    add_p(doc, "В самом PostgreSQL для поиска проблем производительности предусмотрены два штатных механизма. Расширение pg_stat_statements [2] собирает общую статистику по нормализованным шаблонам запросов в разделяемой памяти, а модуль auto_explain [3] записывает в журнал сервера фактические планы выполнения для запросов, которые выполнялись дольше заданного порога. Однако по отдельности эти инструменты неудобны при повседневной работе. Из таблицы pg_stat_statements нельзя увидеть структуру плана и понять, на каком именно операторе теряется время, а журнал auto_explain представляет собой поток многострочного текста и вложенных JSON-блоков, которые приходится вручную искать, сопоставлять с запросами и анализировать [14, 15].")
    add_p(doc, "Объектом исследования в работе выступают процессы выполнения, протоколирования и статистического профилирования SQL-запросов в СУБД PostgreSQL.")
    add_p(doc, "Предметом исследования являются способы автоматического сбора и разбора данных модулей auto_explain и pg_stat_statements, алгоритмы анализа деревьев планов выполнения и правила выработки рекомендаций по оптимизации запросов и индексов.")
    add_p(doc, "Целью курсовой работы является проектирование и реализация клиент-серверной системы PgTrace для профилирования нагрузки PostgreSQL, трассировки медленных запросов, наглядного отображения деревьев планов выполнения и автоматической генерации проверяемых рекомендаций по оптимизации.")
    add_p(doc, "Задача декомпозирована на этапы получения исходной телеметрии, ее хранения и последующей обработки. В соответствии с этим сформулированы следующие задачи работы:")
    for t in [
        "изучить принципы работы модулей auto_explain и pg_stat_statements в PostgreSQL 16 и сравнить существующие средства диагностики запросов;",
        "спроектировать архитектуру системы и схему базы данных для хранения снимков статистики, трассировок, узлов планов и рекомендаций;",
        "реализовать модуль сбора снимков pg_stat_statements с вычислением дельт и парсер журналов auto_explain с расчетом собственного времени выполнения каждого узла (exclusive time);",
        "разработать набор правил для автоматического формирования рекомендаций и механизм экспериментальной проверки ускорения до и после внесения изменений;",
        "создать веб-интерфейс для просмотра трассировок и планов, подготовить контейнеры Docker Compose и проверить работу системы на нагрузочном стенде."
    ]:
        add_bullet(doc, t)
    add_p(doc, "Теоретическая значимость работы состоит в систематизации типовых проблем планов выполнения (полного сканирования с отсевом строк, дисковой сортировки, ошибок оценки числа строк, частых однотипных обращений) и формализации порядка столбцов при построении составных индексов. Практическая значимость заключается в создании рабочего приложения PgTrace, которое позволяет автоматизировать разбор трассировок и проверять эффект от предложенных индексов.")

    # ГЛАВА 1
    add_chapter(doc, "ГЛАВА 1. АНАЛИЗ ПРЕДМЕТНОЙ ОБЛАСТИ", new_page=True, bm_name="bm_ch1")
    add_section(doc, "1.1. Общая характеристика и сравнение аналогов", bm_name="bm_s11")
    add_p(doc, "Диагностика производительности SQL-запросов в PostgreSQL обычно строится на сочетании двух видов данных: накопленной статистики по шаблонам запросов и подробных планов выполнения отдельных медленных обращений [1, 14]. Первый уровень данных формирует расширение pg_stat_statements [2]. Оно перехватывает выполняемые запросы, заменяет константы на параметры $1, $2, присваивает шаблону идентификатор queryid и подсчитывает число вызовов (calls), общее и среднее время выполнения (total_exec_time, mean_exec_time), число прочитанных и взятых из буферного кэша блоков (shared_blks_read, shared_blks_hit), а также объем временных файлов (temp_blks_written).")
    add_p(doc, "Второй уровень обеспечивает модуль auto_explain [3]. Его преимущество перед ручным запуском команды EXPLAIN ANALYZE состоит в том, что план записывается автоматически прямо во время работы приложения с реальными параметрами и текущим состоянием кэша. При включенных опциях log_analyze, log_buffers и log_format = 'json' в журнал сервера попадает полное дерево операторов плана с временем выполнения каждого узла, оценкой и реальным числом строк и счетчиками буферов [15].")
    add_p(doc, "На практике совместная работа с этими двумя источниками вызывает сложности. Представление pg_stat_statements хранит только суммарные значения с момента последнего сброса и не показывает динамику по времени. Многоуровневые JSON-планы в логах сложно читать глазами без визуализации. Кроме того, администратору приходится самостоятельно сопоставлять медленный шаблон из статистики с записью в логе и вручную проверять, действительно ли предложенный индекс ускорит запрос.")
    add_p(doc, "В ходе анализа предметной области были рассмотрены существующие инструменты мониторинга и профилирования PostgreSQL:")
    add_bullet(doc, "pgBadger [4] представляет собой быстрый анализатор журналов PostgreSQL, формирующий статические HTML-отчеты. Он хорошо подходит для разового разбора больших логов, но не работает как интерактивный сервис реального времени, не снимает историю pg_stat_statements и не выдает рекомендаций по индексам;")
    add_bullet(doc, "pgHero [5] является веб-панелью мониторинга с базовыми подсказками по недостающим индексам и списком медленных запросов. Инструмент опирается на текущие срезы pg_stat_statements и системных представлений, но не разбирает деревья планов из логов auto_explain;")
    add_bullet(doc, "PoWA (PostgreSQL Workload Analyzer) [6] собирает историю производительности с использованием pg_stat_statements и дополнительных расширений вроде pg_qualstats. Система функциональна, однако требует установки нескольких сторонних модулей непосредственно в целевую БД и не имеет встроенной проверки ускорения после применения рекомендаций;")
    add_bullet(doc, "pgMustard [7] и сервис explain.dalibo.com [8] специализируются на визуализации одиночных планов EXPLAIN. Они наглядно показывают проблемные узлы вставленного пользователем плана, но не собирают логи с сервера автоматически и не ведут историю нагрузки.")

    add_table_styled(
        doc,
        ["Критерий сравнения", "pgBadger", "pgHero", "PoWA", "Dalibo / pgMustard", "PgTrace"],
        [
            ["Разбор логов auto_explain (JSON)", "Частично", "Нет", "Нет", "Ручной ввод", "Автоматически"],
            ["История и дельты pg_stat_statements", "Нет", "Только срез", "Да", "Нет", "Да (снимки и дельты)"],
            ["Дерево плана и exclusive time", "Нет", "Нет", "Частично", "Да", "Да"],
            ["Генерация SQL-рекомендаций", "Нет", "Базовая", "Через hypopg", "Подсказки", "Да (8 правил)"],
            ["Проверка эффекта (До и После)", "Нет", "Нет", "Нет", "Нет", "Да (встроенный замер)"],
            ["Требования к целевой БД", "Чтение логов", "Стандартные", "Доп. расширения", "Внешний сервис", "Штатные модули PG"],
        ],
        "Таблица 1.1 - Сравнительный анализ инструментов профилирования PostgreSQL",
    )

    add_p(doc, "Как видно из таблицы 1.1, ни один из рассмотренных аналогов не объединяет в одном инструменте автоматический разбор логов auto_explain, историю снимков pg_stat_statements, правила генерации рекомендаций без установки сторонних расширений в целевую БД и встроенную проверку эффекта оптимизации. Это определяет актуальность разработки системы PgTrace.")

    add_section(doc, "1.2. Задачи системы и требования", bm_name="bm_s12")
    add_p(doc, "Разрабатываемая система предназначена для сбора телеметрии производительности PostgreSQL, поиска причин замедления запросов и автоматической подготовки рекомендаций. В рамках работы выделены следующие основные задачи системы:")
    for item in [
        "регистрация и безопасное хранение параметров подключения к одному или нескольким серверам PostgreSQL;",
        "регулярное снятие снимков pg_stat_statements с расчетом приращений между интервалами;",
        "автоматический разбор записей auto_explain из лога сервера в формате JSON и сохранение структуры узлов плана;",
        "поиск проблемных операций в планах и статистике с формированием готовых SQL-рекомендаций;",
        "экспериментальная проверка предложенных DDL-изменений с фиксацией времени выполнения до и после оптимизации;",
        "выгрузка агрегированных метрик в формате системы мониторинга Prometheus [9]."
    ]:
        add_bullet(doc, item)

    add_subhead(doc, "Функциональные требования")
    for item in [
        "добавление, тестирование доступности и удаление подключений к целевым базам данных;",
        "запуск синхронизации статистики и трассировок по запросу пользователя;",
        "визуальное отображение дерева плана EXPLAIN ANALYZE с выделением узлов, потребляющих наибольшую долю времени;",
        "просмотр таблицы шаблонов запросов из pg_stat_statements с показателями вызовов, среднего времени и попаданий в кэш;",
        "работа со списком рекомендаций (просмотр SQL-решения, скрытие, запуск проверки эффективности);",
        "ведение журнала проведенных замеров производительности до и после оптимизации."
    ]:
        add_bullet(doc, item)

    add_subhead(doc, "Нефункциональные требования")
    for item in [
        "безопасность хранения данных: шифрование паролей целевых БД алгоритмом AES/Fernet [10] и защита от SQL-инъекций при формировании запросов;",
        "минимальная нагрузка на исследуемую БД за счет порогового логирования auto_explain и чтения только новых участков лог-файла;",
        "переносимость: работа как через драйвер psycopg [11], так и через консольный клиент psql, развертывание в контейнерах Docker Compose [12];",
        "наблюдаемость: предоставление метрик состояния системы в стандартном формате Prometheus [9]."
    ]:
        add_bullet(doc, item)

    # ГЛАВА 2
    add_chapter(doc, "ГЛАВА 2. АРХИТЕКТУРА СИСТЕМЫ", new_page=True, bm_name="bm_ch2")
    add_section(doc, "2.1. Общая архитектурная модель", bm_name="bm_s21")
    add_p(doc, "Система PgTrace спроектирована по клиент-серверной архитектуре и разделена на четыре основных уровня: веб-интерфейс (Frontend), серверное ядро (Backend), целевые серверы PostgreSQL и собственную базу данных метаданных Metadata DB. Дополнительно поддерживается подключение сервера мониторинга Prometheus [9] для сбора метрик работы системы.")
    add_p(doc, "Веб-интерфейс взаимодействует с серверным приложением по протоколу HTTP REST JSON. Внутри серверной части выделены независимые модули: CredentialCipher отвечает за шифрование паролей подключений, StatCollector за опрос pg_stat_statements и системных каталогов, AutoExplainParser за чтение и разбор JSON-планов из лога, движок правил за формирование рекомендаций, а BenchmarkVerifier за проверку ускорения на реальных запросах. Все собранные данные сохраняются в отдельной базе pgtrace_meta, чтобы история наблюдений не нагружала рабочую СУБД. Общая схема архитектуры приведена на рисунке 2.1.")
    add_figure(doc, ROOT / "docs" / "diagrams" / "fig_2_1_architecture.png", "Рисунок 2.1 - Общая архитектурная схема системы PgTrace", width_cm=15.8)

    add_section(doc, "2.2. Механизм трассировки и профилирования", bm_name="bm_s22")
    add_p(doc, "Процесс обработки телеметрии в системе включает четыре шага: генерацию логов и статистики на стороне PostgreSQL, сбор и разбор сырых данных, анализ по правилам и верификацию изменений. Последовательность передачи данных показана на рисунке 2.2.")
    add_figure(doc, ROOT / "docs" / "diagrams" / "fig_2_2_dataflow.png", "Рисунок 2.2 - Потоки данных и этапы обработки телеметрии", width_cm=16.0)

    add_p(doc, "При опросе pg_stat_statements [2] сборщик StatCollector забирает показатели только по целевой базе данных и отфильтровывает служебные запросы самого инструмента. Для каждого запроса строится нормализованный отпечаток fingerprint_hash (SHA-256 от приведенного к единому виду SQL-текста). Это позволяет в дальнейшем связывать шаблоны из pg_stat_statements с конкретными медленными трассировками из auto_explain. Сравнивая текущий снимок с предыдущим, система вычисляет дельты delta_calls и delta_exec_time_ms, что дает картину нагрузки за последний интервал времени.")
    add_p(doc, "При разборе планов из auto_explain [3] важно учитывать особенность формата PostgreSQL: значение Actual Total Time в каждом родительском узле является кумулятивным (inclusive), то есть включает время работы всех его дочерних узлов [14]. Если выводить это значение напрямую, самым долгим всегда будет выглядеть корневой оператор вроде Limit или Gather. Чтобы найти реальный источник задержки, парсер рекурсивно обходит дерево Plans и для каждого узла вычисляет его собственное время (exclusive_time_ms) с учетом числа циклов (Actual Loops):")
    add_p(doc, "T_excl(node) = max(0, T_act(node) * Loops(node) - sum_{c in children(node)} T_act(c) * Loops(c)).",
          align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, space_before=6, space_after=6, italic=True)
    add_p(doc, "Отношение полученного собственного времени к общей длительности запроса дает долю узла time_share_pct. На основании этой метрики интерфейс визуально выделяет те операторы, которые действительно отнимают основное время выполнения.")

    add_section(doc, "2.3. Модель анализа планов и генерации рекомендаций", bm_name="bm_s23")
    add_p(doc, "Анализатор системы объединяет восемь правил, разделенных по источнику данных: правила для деревьев планов auto_explain и правила для агрегированной статистики pg_stat_statements и pg_stat_user_indexes [15]. Перечень реализованных правил приведен в таблице 2.1.")

    add_table_styled(
        doc,
        ["Код правила", "Источник данных", "Условие срабатывания", "Предлагаемое решение"],
        [
            ["SEQ_SCAN_MISSING_INDEX", "План auto_explain", "Seq Scan по таблице от 5000 строк с отбросом строк фильтром или дорогим соединением", "CREATE INDEX CONCURRENTLY по столбцу фильтра или соединения"],
            ["COMPOSITE_INDEX_RECOMMENDATION", "План auto_explain", "Несколько условий в Filter или сочетание фильтра с ORDER BY", "Составной B-Tree индекс (сначала равенство, затем диапазон)"],
            ["JSONB_GIN_INDEX", "План auto_explain", "Seq Scan с оператором поиска по JSONB (@>)", "CREATE INDEX ... USING GIN (column)"],
            ["EXTERNAL_DISK_SORT", "План auto_explain", "Sort Method = external merge и Sort Space Type = Disk", "Индекс под ORDER BY или увеличение work_mem"],
            ["HASH_BATCH_SPILL", "План auto_explain", "Hash Batches > 1 в операторе Hash или Hash Join", "Увеличение work_mem на сессию или фильтрация выборки"],
            ["STALE_STATISTICS_CARDINALITY", "План auto_explain", "Расхождение Plan Rows и Actual Rows в 10 и более раз", "Выполнение ANALYZE для таблицы"],
            ["HIGH_FREQ_N_PLUS_ONE", "pg_stat_statements", "Более 40 вызовов, среднее время < 15 мс, высокая доля в общей нагрузке", "Замена цикла запросов на пакетный ANY($1) или JOIN"],
            ["LOW_CACHE_HIT_RATIO / UNUSED_INDEX", "pg_stat_statements / pg_stat_user_indexes", "Доля попаданий в кэш < 85% или индекс > 512 КБ с idx_scan = 0", "Настройка shared_buffers или удаление лишнего индекса"],
        ],
        "Таблица 2.1 - Правила автоматической генерации рекомендаций",
    )

    add_p(doc, "При формировании составного индекса (правило COMPOSITE_INDEX_RECOMMENDATION) парсер разбирает строку Filter из JSON-плана и разделяет столбцы на две группы: предикаты точного равенства (=) и предикаты диапазона (>=, <=, >, <, BETWEEN, LIKE). В соответствии с устройством B-Tree индексов PostgreSQL [1, 15] первыми в ключе индекса размещаются столбцы равенства, а за ними следуют столбцы диапазона и сортировки. Такой порядок позволяет эффективно сужать диапазон поиска в индексном дереве.")

    add_section(doc, "2.4. Хранение данных и модель безопасности", bm_name="bm_s24")
    add_p(doc, "База данных метаданных pgtrace_meta работает под управлением PostgreSQL 16 и состоит из семи таблиц с внешними ключами и каскадным удалением при удалении подключения. Для защиты учетных записей целевых БД пароль в таблице connections хранится в зашифрованном виде. Перед сохранением применяется симметричное шифрование Fernet (AES-128 в режиме CBC с контролем целостности HMAC-SHA256) [10], а ключ формируется через хеширование SHA-256 от секретного параметра конфигурации.")
    add_p(doc, "Чтобы избежать дублей при повторном чтении журнала сервера, для каждой трассировки вычисляется уникальный хеш trace_hash. Для рекомендаций используется ключ дедупликации dedup_key, который сохраняет статус уже обработанных пользователем советов (NEW, APPLIED, DISMISSED) при последующих синхронизациях. ER-диаграмма базы метаданных представлена на рисунке 2.3.")
    add_figure(doc, ROOT / "docs" / "diagrams" / "fig_2_3_er_diagram.png", "Рисунок 2.3 - ER-диаграмма базы данных метаданных PgTrace", width_cm=15.8)

    # ГЛАВА 3
    add_chapter(doc, "ГЛАВА 3. РЕАЛИЗАЦИЯ СИСТЕМЫ", new_page=True, bm_name="bm_ch3")
    add_section(doc, "3.1. Технологический стек", bm_name="bm_s31")
    add_p(doc, "Выбор технологий для реализации системы обусловлен задачами разбора вложенных JSON-планов, работы с СУБД PostgreSQL и удобства запуска в изолированном окружении:")
    for item in [
        "серверная часть написана на Python 3.13 с использованием фреймворка Flask 3.1 [13], библиотек pydantic, sqlparse и cryptography [10];",
        "для работы с PostgreSQL реализован адаптер PgClient, который использует драйвер psycopg 3 [11] в контейнерной сборке и автоматически переключается на консольную утилиту psql (с выборкой через CTE и json_agg) при отсутствии бинарного драйвера;",
        "в качестве целевой СУБД и хранилища метаданных применена PostgreSQL 16.13 [1] с модулями pg_stat_statements [2] и auto_explain [3];",
        "веб-интерфейс реализован как одностраничное приложение (HTML5, CSS3, JavaScript ES6+) без внешних сборщиков и тяжелых фреймворков;",
        "развертывание и сбор метрик обеспечены через Docker Compose [12] и экспортер Prometheus [9]."
    ]:
        add_bullet(doc, item)

    add_section(doc, "3.2. Конфигурация PostgreSQL, сбор статистики и парсинг трассировок", bm_name="bm_s32")
    add_p(doc, "Для включения трассировки на стороне наблюдаемого сервера в файле postgresql.conf прописывается предварительная загрузка библиотек pg_stat_statements и auto_explain. На тестовом стенде порог логирования auto_explain.log_min_duration задан равным 5 мс (для промышленных баз обычно выбирают 100-500 мс), а формат вывода установлен в JSON (листинг 3.1).")
    add_code_listing(
        doc,
        """shared_preload_libraries = 'pg_stat_statements,auto_explain'
pg_stat_statements.max = 10000
pg_stat_statements.track = all
auto_explain.log_min_duration = '5ms'
auto_explain.log_analyze = on
auto_explain.log_buffers = on
auto_explain.log_timing = on
auto_explain.log_nested_statements = on
auto_explain.log_format = 'json'
logging_collector = on""",
        "Листинг 3.1 - Настройка модулей профилирования в postgresql.conf",
    )

    add_p(doc, "Схема хранения разобранных трассировок в pgtrace_meta задается DDL-скриптом (листинг 3.2). Таблица explain_traces хранит исходный JSON-план в поле типа JSONB и сводные метрики, а таблица plan_nodes содержит плоский список узлов со ссылками parent_node_index.")
    add_code_listing(
        doc,
        """CREATE TABLE IF NOT EXISTS explain_traces (
    id BIGSERIAL PRIMARY KEY,
    connection_id INTEGER NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    query_template_id INTEGER REFERENCES query_templates(id) ON DELETE SET NULL,
    captured_at TIMESTAMP NOT NULL DEFAULT NOW(),
    duration_ms DOUBLE PRECISION NOT NULL,
    query_text TEXT NOT NULL,
    raw_plan_json JSONB NOT NULL,
    root_node_type VARCHAR(128) NOT NULL,
    total_cost DOUBLE PRECISION NOT NULL DEFAULT 0,
    actual_rows BIGINT NOT NULL DEFAULT 0,
    shared_hit_blocks BIGINT NOT NULL DEFAULT 0,
    shared_read_blocks BIGINT NOT NULL DEFAULT 0,
    trace_hash VARCHAR(64) NOT NULL UNIQUE
);""",
        "Листинг 3.2 - Создание таблицы explain_traces в базе метаданных",
    )

    add_p(doc, "Парсер в модуле auto_explain_parser.py читает конец лог-файла, находит строки вида «LOG: duration: ... ms plan:» по регулярному выражению, выделяет JSON-блок по балансу фигурных скобок и передает дерево Plan в функцию flatten_plan_tree (листинг 3.3).")
    add_code_listing(
        doc,
        """def flatten_plan_tree(root_plan: dict, total_duration_ms: float | None = None):
    nodes = []
    denom = max(total_duration_ms or _node_inclusive_ms(root_plan), 0.001)
    def walk(node, parent_idx, path):
        idx = len(nodes)
        children = node.get("Plans") or []
        inclusive_ms = _node_inclusive_ms(node)
        children_ms = sum(_node_inclusive_ms(ch) for ch in children)
        exclusive_ms = max(0.0, inclusive_ms - children_ms)
        time_share = min(100.0, round((exclusive_ms / denom) * 100.0, 2))
        nodes.append(ParsedPlanNode(
            node_index=idx, parent_node_index=parent_idx, node_path=path,
            node_type=str(node.get("Node Type", "Unknown")),
            relation_name=node.get("Relation Name"),
            exclusive_time_ms=round(exclusive_ms, 3),
            time_share_pct=time_share, ...
        ))
        for child_i, child in enumerate(children):
            walk(child, idx, f"{path}.{child_i}")
    walk(root_plan, None, "0")
    return nodes""",
        "Листинг 3.3 - Разбор дерева плана и расчет собственного времени узла",
    )

    add_section(doc, "3.3. Реализация движка анализа и верификации рекомендаций", bm_name="bm_s33")
    add_p(doc, "Модуль анализа правил (backend/analyzer/rules.py) проверяет узлы плана на соответствие восьми условиям. На листинге 3.4 показана функция extract_filter_columns, которая выделяет из текстового условия Filter поля точного равенства и диапазона с учетом приведений типов PostgreSQL (например, (region)::text = ...).")
    add_code_listing(
        doc,
        """def extract_filter_columns(filter_expr: str, known_columns: list[str]):
    if not filter_expr or not known_columns:
        return [], []
    eq_cols, range_cols = [], []
    col_set = set(known_columns)
    eq_re = re.compile(r"\\(?\\b([a-zA-Z_][a-zA-Z0-9_]*)\\)?(?:::[a-zA-Z0-9_ ]+)?\\s*=\\s*")
    rng_re = re.compile(
        r"\\(?\\b([a-zA-Z_][a-zA-Z0-9_]*)\\)?(?:::[a-zA-Z0-9_ ]+)?\\s*"
        r"(?:>=|<=|>|<|~~|\\b(?:BETWEEN|IN|ILIKE|LIKE)\\b)", re.IGNORECASE
    )
    for col in eq_re.findall(filter_expr):
        if col in col_set and col not in eq_cols:
            eq_cols.append(col)
    for col in rng_re.findall(filter_expr):
        if col in col_set and col not in eq_cols and col not in range_cols:
            range_cols.append(col)
    return eq_cols, range_cols""",
        "Листинг 3.4 - Извлечение столбцов равенства и диапазона из выражения Filter",
    )

    add_p(doc, "Для проверки рекомендаций в модуле backend/analyzer/verifier.py реализован класс BenchmarkVerifier. Перед выполнением DDL-команды он запускает EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) для исходного запроса, затем создает рекомендованный индекс, обновляет статистику командой ANALYZE и повторно замеряет время и стоимость плана, сохраняя результат в таблицу benchmark_runs.")

    add_section(doc, "3.4. Пользовательский интерфейс и визуализация планов", bm_name="bm_s34")
    add_p(doc, "Веб-интерфейс приложения разделен на шесть вкладок с общей панелью выбора целевой БД и кнопками запуска тестовой нагрузки и синхронизации.")
    add_p(doc, "На рисунке 3.1 показана главная страница обзора производительности. Здесь отображаются основные метрики (6 трассировок auto_explain, среднее время медленного запроса 15.72 мс, число активных рекомендаций, 100% попаданий в буферный кэш), список наиболее тяжелых запросов из pg_stat_statements и статистика сканирования таблиц.")
    add_figure(doc, ROOT / "docs" / "screenshots" / "01_overview.png", "Рисунок 3.1 - Главный экран обзора производительности PgTrace", width_cm=15.8)

    add_p(doc, "На рисунке 3.2 приведена вкладка трассировок auto_explain. В левой части выбирается конкретный медленный запрос, а в правой строится дерево плана выполнения. Узлы окрашиваются в зависимости от их доли в общем времени (красным цветом помечаются узкие места с долей от 45%, оранжевым от 20 до 45%, зеленым менее 20%), выводятся exclusive time, ожидаемое и фактическое число строк и количество отброшенных фильтром записей.")
    add_figure(doc, ROOT / "docs" / "screenshots" / "02_traces_graph.png", "Рисунок 3.2 - Дерево плана выполнения во вкладке трассировок", width_cm=15.8)

    add_p(doc, "На рисунке 3.3 представлена вкладка профиля pg_stat_statements, где видны число вызовов (включая частый запрос из 120 вызовов по паттерну N+1), среднее и максимальное время выполнения и процент попаданий в кэш. На рисунке 3.4 показаны карточки автоматических рекомендаций с уровнем критичности, пояснением проблемы, SQL-скриптом и зеленым блоком с подтвержденным результатом после верификации.")
    add_figure(doc, ROOT / "docs" / "screenshots" / "03_pg_stat_statements.png", "Рисунок 3.3 - Сводный профиль запросов из pg_stat_statements", width_cm=15.8)
    add_figure(doc, ROOT / "docs" / "screenshots" / "04_recommendations.png", "Рисунок 3.4 - Список автоматических рекомендаций и статус проверки", width_cm=15.8)

    add_p(doc, "На рисунках 3.5 и 3.6 показаны таблица проведенных бенчмарков (сравнение времени и Cost до и после оптимизации) и раздел управления подключениями к серверам PostgreSQL.")
    add_figure(doc, ROOT / "docs" / "screenshots" / "05_benchmarks.png", "Рисунок 3.5 - История верификации рекомендаций (До и После)", width_cm=15.8)
    add_figure(doc, ROOT / "docs" / "screenshots" / "06_connections.png", "Рисунок 3.6 - Вкладка управления подключениями к базам данных", width_cm=15.8)

    add_section(doc, "3.5. Экспериментальное тестирование и оценка эффективности", bm_name="bm_s35")
    add_p(doc, "Тестирование системы выполнялось в два этапа: модульная проверка логики и нагрузочный эксперимент на реальной базе данных PostgreSQL 16.13. В модульном тестировании с помощью pytest были проверены 8 сценариев: шифрование и дешифрование паролей, нормализация SQL-отпечатков, разбор лога auto_explain и подсчет exclusive time, парсинг фильтров, срабатывание правил индексирования, сортировки, кардинальности, N+1 и неиспользуемых индексов, а также работоспособность HTTP API. Все 8 тестов прошли без ошибок.")
    add_p(doc, "Для нагрузочного эксперимента была развернута тестовая база ecommerce_target объемом 710 000 записей в пяти таблицах: customers (40 000 строк), products (10 000 строк), orders (180 000 строк), order_items (360 000 строк) и event_logs (120 000 строк). На таблицах отсутствовали вторичные индексы, а на таблице event_logs был специально оставлен неиспользуемый индекс idx_event_logs_unused_source (0.81 МБ). После запуска типовой нагрузки система собрала 6 трассировок и 5 шаблонов запросов, сформировала 5 рекомендаций и выполнила верификацию индексов. Полученные замеры сведены в таблицу 3.1 и показаны на рисунке 3.7.")

    bms = METRICS.get("benchmarks", [])
    bm_rows = []
    for b in bms:
        bm_rows.append([
            b["scenario_name"].replace("Отсутствует индекс на таблице ", ""),
            f"{b['before_ms']} мс",
            f"{b['after_ms']} мс",
            f"{b['before_cost']} -> {b['after_cost']}",
            f"x{b['speedup_factor']}",
        ])
    add_table_styled(
        doc,
        ["Сценарий / целевой индекс", "Время До", "Время После", "Cost (До -> После)", "Ускорение"],
        bm_rows,
        "Таблица 3.1 - Результаты проверки рекомендаций на тестовом стенде PostgreSQL 16",
    )

    add_figure(doc, ROOT / "docs" / "diagrams" / "fig_3_5_benchmark_chart.png", "Рисунок 3.7 - Сравнение времени выполнения запросов до и после применения рекомендаций", width_cm=15.5)

    add_p(doc, "Из полученных данных следует, что составной индекс (region, status, created_at) на таблице orders сократил время выполнения фильтруемого запроса с 9.779 мс до 0.174 мс (в 56.2 раза, при снижении стоимости Cost с 5362.61 до 203.22). Индекс (total_amount, created_at) ускорил выборку с сортировкой с 14.963 мс до 0.337 мс (в 44.4 раза). В запросе с соединением таблиц orders и order_items создание индекса только на orders(customer_id) дало прирост в 1.16 раза, поскольку основную часть времени занимало последовательное сканирование 360 000 строк таблицы order_items. При проверке рекомендации на order_items(order_id) время выполнения снизилось с 21.083 мс до 7.122 мс (в 2.96 раза). Также анализатор обнаружил неиспользуемый индекс idx_event_logs_unused_source с нулевым числом обращений.")

    add_section(doc, "3.6. Деплой, мониторинг и перспективы развития", bm_name="bm_s36")
    add_p(doc, "Для быстрого развертывания стенда подготовлен файл docker-compose.yml [12] (листинг 3.5), который запускает целевую БД target-db с примонтированным postgresql.conf, базу метаданных metadata-db, веб-приложение pgtrace-app и сервер Prometheus [9], собирающий метрики с адреса /metrics каждые 15 секунд.")
    add_code_listing(
        doc,
        """services:
  target-db:
    image: postgres:16-alpine
    volumes:
      - ./pg_config/postgresql.conf:/etc/postgresql/postgresql.conf:ro
      - ./sql/init_demo_workload.sql:/docker-entrypoint-initdb.d/01_init.sql:ro
      - pg_target_logs:/var/lib/postgresql/data/log
    command: ["postgres", "-c", "config_file=/etc/postgresql/postgresql.conf"]
  metadata-db:
    image: postgres:16-alpine
    volumes:
      - ./sql/init_metadata.sql:/docker-entrypoint-initdb.d/01_init.sql:ro
  pgtrace-app:
    build: .
    ports: ["8080:8080"]
    volumes:
      - pg_target_logs:/var/log/target_pg:ro
  prometheus:
    image: prom/prometheus:latest
    ports: ["9090:9090"]""",
        "Листинг 3.5 - Описание сервисов в файле docker-compose.yml",
    )

    add_p(doc, "В качестве дальнейшего развития проекта можно выделить подключение расширения hypopg для оценки виртуальных индексов без их физического создания, добавление оповещений о появлении новых медленных планов и поддержку сбора логов из централизованных хранилищ вроде Grafana Loki.")

    # ЗАКЛЮЧЕНИЕ
    add_chapter(doc, "ЗАКЛЮЧЕНИЕ", new_page=True, bm_name="bm_conc")
    add_p(doc, "В рамках курсовой работы разработана система трассировки и профилирования медленных запросов PostgreSQL с автоматическими рекомендациями PgTrace. Поставленные задачи выполнены в полном объеме:")
    for item in [
        "выполнен анализ предметной области и сравнение пяти существующих решений, определены требования к разрабатываемому сервису;",
        "спроектирована и реализована база данных метаданных из семи таблиц с шифрованием паролей подключений алгоритмом AES/Fernet;",
        "разработаны сборщик снимков pg_stat_statements с расчетом дельт и парсер JSON-логов auto_explain, вычисляющий собственное время работы каждого узла плана;",
        "реализован движок из восьми правил поиска узких мест (отсутствующие и составные индексы, GIN для JSONB, внешние сортировки, ошибки кардинальности, паттерн N+1, просадки кэша, неиспользуемые индексы);",
        "создан веб-интерфейс с построением дерева плана и модулем верификации рекомендаций, показавшим на тестовой базе объемом 710 000 записей ускорение медленных запросов до 56.2 раза."
    ]:
        add_bullet(doc, item)
    add_p(doc, "Система протестирована модульными тестами и на реальном экземпляре PostgreSQL 16.13 и может использоваться для диагностики и оптимизации баз данных.")

    # СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ (ГОСТ 7.1-2003, ГОСТ 7.80-2000, ГОСТ 7.82-2001)
    add_chapter(doc, "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ", new_page=True, bm_name="bm_refs")
    refs = [
        "1. PostgreSQL 16. Documentation [Электронный ресурс] / The PostgreSQL Global Development Group. - Режим доступа: https://www.postgresql.org/docs/16/index.html (дата обращения: 30.11.2026).",
        "2. PostgreSQL 16. F.30. pg_stat_statements - track planning and execution statistics of all SQL statements executed [Электронный ресурс]. - Режим доступа: https://www.postgresql.org/docs/16/pgstatstatements.html (дата обращения: 30.11.2026).",
        "3. PostgreSQL 16. F.3. auto_explain - log execution plans of slow queries [Электронный ресурс]. - Режим доступа: https://www.postgresql.org/docs/16/auto-explain.html (дата обращения: 30.11.2026).",
        "4. pgBadger - A fast PostgreSQL Log Analyzer [Электронный ресурс] / Gilles Darold. - Режим доступа: https://pgbadger.darold.net (дата обращения: 30.11.2026).",
        "5. PgHero - A performance dashboard for Postgres [Электронный ресурс] / Andrew Kane. - Режим доступа: https://github.com/ankane/pghero (дата обращения: 30.11.2026).",
        "6. PoWA - PostgreSQL Workload Analyzer [Электронный ресурс] / PoWA Team. - Режим доступа: https://powa.readthedocs.io (дата обращения: 30.11.2026).",
        "7. pgMustard - Explain analyze tool for PostgreSQL [Электронный ресурс]. - Режим доступа: https://www.pgmustard.com (дата обращения: 30.11.2026).",
        "8. Dalibo PostgreSQL Execution Plan Visualizer [Электронный ресурс]. - Режим доступа: https://explain.dalibo.com (дата обращения: 30.11.2026).",
        "9. Prometheus - Monitoring system & time series database [Электронный ресурс] / Cloud Native Computing Foundation. - Режим доступа: https://prometheus.io/docs/introduction/overview/ (дата обращения: 30.11.2026).",
        "10. Cryptography - Fernet (symmetric encryption) specification [Электронный ресурс] / Python Cryptographic Authority. - Режим доступа: https://cryptography.io/en/latest/fernet/ (дата обращения: 30.11.2026).",
        "11. Psycopg 3 - PostgreSQL database adapter for Python [Электронный ресурс] / Daniele Varrazzo. - Режим доступа: https://www.psycopg.org/psycopg3/docs/ (дата обращения: 30.11.2026).",
        "12. Docker Compose Documentation [Электронный ресурс] / Docker Inc. - Режим доступа: https://docs.docker.com/compose/ (дата обращения: 30.11.2026).",
        "13. Flask Web Development Framework Documentation [Электронный ресурс] / Pallets Projects. - Режим доступа: https://flask.palletsprojects.com (дата обращения: 30.11.2026).",
        "14. Рогов, Е. В. PostgreSQL 16 изнутри / Е. В. Рогов. - Москва : ДМК Пресс, 2024. - 664 с. - ISBN 978-5-93700-274-7.",
        "15. Домбровская, Г. Оптимизация запросов в PostgreSQL / Г. Домбровская, Б. Новиков, А. Бейликова. - Санкт-Петербург : БХВ-Петербург, 2022. - 288 с. - ISBN 978-5-9775-1158-2.",
    ]
    for ref in refs:
        add_p(doc, ref, align=WD_ALIGN_PARAGRAPH.JUSTIFY, indent=0, space_after=4, size=14)


def verify_doc(path: Path) -> None:
    doc = Document(str(path))
    full_text = "\n".join(p.text for p in doc.paragraphs)
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                full_text += "\n" + cell.text
    assert "\u2014" not in full_text, "Found em-dash (—) in document!"
    assert "\u2013" not in full_text, "Found en-dash (–) in document!"
    for i in range(1, 16):
        assert f"[{i}]" in full_text, f"Missing citation [{i}] in document!"
    print(f"Verified OK: 0 em-dashes, 0 en-dashes, all citations [1]-[15] present. Paragraphs: {len(doc.paragraphs)}")


def main() -> None:
    doc = configure_document()
    build_title_and_task(doc)
    build_toc(doc)
    build_body(doc)
    doc.save(str(OUT_DOCS))
    shutil.copy2(OUT_DOCS, OUT_ROOT)
    verify_doc(OUT_ROOT)
    print(f"Saved GOST coursework docx to: {OUT_ROOT}")


if __name__ == "__main__":
    main()
