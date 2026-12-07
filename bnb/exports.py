"""Exports des rapports et des données : CSV (Excel en français), classeur Excel (.xlsx), PDF, archive ZIP de CSV."""
import csv
import io
import re
import zipfile
from datetime import date, datetime
from decimal import Decimal

from django.http import HttpResponse
from django.utils import timezone
from django.utils.http import content_disposition_header

from .utils import fmt_money

MARKET, CAISSE = '#cf430f', '#1d4ed8'
SERIES = {'rm': MARKET, 'rc': CAISSE}


def slug(s):
    s = re.sub(r'[^\w-]+', '-', (s or '').lower(), flags=re.U).strip('-')
    return s[:60] or 'bnb'


def fmt(v, kind):
    """Valeur lisible (page et PDF)."""
    if v is None or v == '':
        return ''
    if kind == 'money':
        return fmt_money(v)
    if kind == 'int':
        return f'{int(v):,}'.replace(',', ' ')
    if kind == 'pct':
        return f'{float(v):.1f} %'.replace('.', ',')
    if kind == 'num':
        return f'{float(v):.1f}'.replace('.', ',').replace(',0', '')
    if kind == 'hours':
        h = float(v)
        return f'{int(h)} h {int(round((h - int(h)) * 60)):02d}' if h >= 1 else f'{int(round(h * 60))} min'
    if kind == 'minutes':
        return f'{int(round(float(v)))} min'
    if kind == 'datetime' and isinstance(v, datetime):
        return v.strftime('%d/%m/%Y %H:%M')
    if kind in ('date', 'datetime') and isinstance(v, date):
        return v.strftime('%d/%m/%Y')
    return str(v)


def _csv_cell(v, kind):
    if v is None:
        return ''
    if isinstance(v, (Decimal, float)) and kind not in ('text',):
        return f'{v:.2f}'.replace('.', ',') if kind in ('money', 'pct', 'num', 'hours') else str(v)
    if isinstance(v, datetime):
        return v.strftime('%d/%m/%Y %H:%M')
    if isinstance(v, date):
        return v.strftime('%d/%m/%Y')
    return str(v)


def csv_bytes(cols, rows, total=None):
    buf = io.StringIO()
    buf.write('﻿')  # Excel reconnaît l'UTF-8 (accents)
    w = csv.writer(buf, delimiter=';')
    w.writerow([c[0] for c in cols])
    for r in rows + ([total] if total else []):
        w.writerow([_csv_cell(v, k) for v, (_, k) in zip(r, cols)])
    return buf.getvalue().encode('utf-8')


# ---------------------------------------------------------------- Excel

XL_FMT = {'money': '"$"#,##0.00', 'int': '#,##0', 'pct': '0.0%', 'num': '0.0', 'hours': '0.0" h"', 'minutes': '0" min"',
          'date': 'dd/mm/yyyy', 'datetime': 'dd/mm/yyyy hh:mm'}


def _xl_value(v, kind):
    if v is None:
        return None
    if isinstance(v, datetime):
        return timezone.localtime(v).replace(tzinfo=None) if timezone.is_aware(v) else v
    if kind == 'pct' and isinstance(v, (int, float, Decimal)):
        return float(v) / 100
    if isinstance(v, Decimal):
        return float(v)
    return v


def _sheet_name(name, used):
    n = re.sub(r'[\[\]:*?/\\]', '-', name)[:31] or 'Feuille'
    base, i = n, 2
    while n in used:
        n = f'{base[:28]} {i}'
        i += 1
    used.add(n)
    return n


def _table(ws, cols, rows, total=None, start=1):
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    head = PatternFill('solid', fgColor='1747D1')
    for j, (label, _) in enumerate(cols, 1):
        c = ws.cell(row=start, column=j, value=label)
        c.font = Font(bold=True, color='FFFFFF')
        c.fill = head
        c.alignment = Alignment(vertical='center', wrap_text=True)
    widths = [max(10, min(40, len(c[0]) + 2)) for c in cols]
    for i, r in enumerate(rows, start + 1):
        for j, (v, (_, kind)) in enumerate(zip(r, cols), 1):
            c = ws.cell(row=i, column=j, value=_xl_value(v, kind))
            if kind in XL_FMT and v is not None:
                c.number_format = XL_FMT[kind]
            if isinstance(v, str):
                widths[j - 1] = max(widths[j - 1], min(50, len(v) + 2))
    last = start + len(rows)
    if total and rows:
        tr = last + 1
        for j, (v, (_, kind)) in enumerate(zip(total, cols), 1):
            col = get_column_letter(j)
            if kind in ('money', 'int') and isinstance(v, (int, float, Decimal)) and not isinstance(v, bool):
                c = ws.cell(row=tr, column=j, value=f'=SUBTOTAL(9,{col}{start + 1}:{col}{last})')  # suit les filtres
                c.number_format = XL_FMT[kind]
            else:
                c = ws.cell(row=tr, column=j, value=_xl_value(v, kind) if kind != 'pct' else None)
            c.font = Font(bold=True)
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.freeze_panes = ws.cell(row=start + 1, column=1)
    if rows:
        ws.auto_filter.ref = f'A{start}:{get_column_letter(len(cols))}{last}'


def xlsx_bytes(sheets, title='', meta=()):
    """sheets : [(nom, colonnes, lignes, total)] ; meta : lignes d'en-tête de la feuille « À propos »."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    used = set()
    ws = wb.active
    ws.title = _sheet_name('À propos', used)
    ws['A1'] = title or 'Boutique nde Biso'
    ws['A1'].font = Font(bold=True, size=14)
    for i, (k, v, kind) in enumerate(meta, 3):
        ws.cell(row=i, column=1, value=k).font = Font(bold=True)
        c = ws.cell(row=i, column=2, value=_xl_value(v, kind))
        if kind in XL_FMT:
            c.number_format = XL_FMT[kind]
    ws.cell(row=len(meta) + 4, column=1, value='Généré par Boutique nde Biso le ' + timezone.localtime().strftime('%d/%m/%Y à %H:%M'))
    ws.column_dimensions['A'].width = 34
    ws.column_dimensions['B'].width = 40
    for name, cols, rows, total in sheets:
        _table(wb.create_sheet(_sheet_name(name, used)), cols, rows, total)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def report_xlsx(r):
    meta = [('Rapport', r.title, 'text'), ('Période', r.period, 'text'), ('Périmètre', r.scope, 'text')]
    meta += [(k[0], k[1], k[2] if k[2] in XL_FMT else 'text') for k in r.kpis]
    return xlsx_bytes([(r.title, r.cols, r.rows, r.total)], f'{r.title} · {r.scope}', meta)


# ---------------------------------------------------------------- PDF

def _p(s):
    """Texte sûr pour les polices standard du PDF (caractères absents remplacés)."""
    s = (str(s) if s is not None else '').replace('\u202f', '\u00a0').replace('\u2009', ' ').replace('\u2192', '->')
    return s.encode('cp1252', 'replace').decode('cp1252').replace('&', '&amp;').replace('<', '&lt;')


def _chart(r, width):
    from reportlab.graphics.charts.barcharts import VerticalBarChart
    from reportlab.graphics.shapes import Drawing, Rect, String
    from reportlab.lib import colors
    ch = r.chart
    if not ch or not ch['labels'] or not any(any(float(v or 0) for v in s[2]) for s in ch['series']):
        return None
    d = Drawing(width, 150)
    bc = VerticalBarChart()
    bc.x, bc.y, bc.width, bc.height = 40, 28, width - 50, 110
    bc.data = [[float(v or 0) for v in s[2]] for s in ch['series']]
    n = len(ch['labels'])
    step = max(1, -(-n // 16))
    bc.categoryAxis.categoryNames = [_p(lab) if i % step == 0 else '' for i, lab in enumerate(ch['labels'])]
    bc.categoryAxis.labels.fontSize = 6.5
    bc.categoryAxis.labels.fontName = 'Helvetica'
    bc.valueAxis.labels.fontName = 'Helvetica'
    bc.categoryAxis.labels.angle = 0 if n <= 10 else 30
    bc.categoryAxis.labels.boxAnchor = 'n' if n <= 10 else 'ne'
    bc.valueAxis.labels.fontSize = 7
    bc.valueAxis.valueMin = 0
    bc.valueAxis.visibleGrid = True
    bc.valueAxis.gridStrokeColor = colors.HexColor('#d6e2f3')
    bc.groupSpacing = 2 if n > 20 else 6
    for i, s in enumerate(ch['series']):
        bc.bars[i].fillColor = colors.HexColor(SERIES.get(s[1], MARKET))
        bc.bars[i].strokeColor = None
    d.add(bc)
    x = 40
    for s in ch['series']:
        d.add(String(x + 12, 140, _p(s[0]), fontSize=8, fontName='Helvetica'))
        d.add(Rect(x, 139, 8, 8, fillColor=colors.HexColor(SERIES.get(s[1], MARKET)), strokeColor=None))
        x += 20 + len(s[0]) * 5
    return d


def report_pdf(r, org='Boutique nde Biso'):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    wide = len(r.cols) > 6
    size = landscape(A4) if wide else A4
    buf = io.BytesIO()
    made = timezone.localtime().strftime('%d/%m/%Y à %H:%M')

    def footer(c, doc):
        c.saveState()
        c.setFont('Helvetica', 7.5)
        c.setFillColor(colors.HexColor('#51607a'))
        c.drawString(15 * mm, 9 * mm, _p(f'{org} · {r.title} · {r.scope} · généré le {made}'))
        c.drawRightString(size[0] - 15 * mm, 9 * mm, f'Page {doc.page}')
        c.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=size, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=16 * mm,
                            title=_p(f'{r.title} · {r.scope}'), author=org)
    ss = getSampleStyleSheet()
    h = ParagraphStyle('h', parent=ss['Title'], fontName='Helvetica-Bold', fontSize=17, alignment=0, spaceAfter=2, textColor=colors.HexColor('#0e1a2e'))
    sub = ParagraphStyle('s', parent=ss['Normal'], fontSize=9.5, textColor=colors.HexColor('#51607a'), leading=13)
    cell = ParagraphStyle('c', parent=ss['Normal'], fontSize=7.6, leading=9.4)
    cellr = ParagraphStyle('cr', parent=cell, alignment=TA_RIGHT)
    kv = ParagraphStyle('kv', parent=ss['Normal'], fontName='Helvetica-Bold', fontSize=12.5, leading=15)
    kl = ParagraphStyle('kl', parent=ss['Normal'], fontSize=7.8, leading=10, textColor=colors.HexColor('#51607a'))
    story = [Paragraph(_p(r.title), h), Paragraph(_p(f'{r.scope} · {r.period}'), sub), Spacer(1, 3 * mm)]
    if r.intro:
        story += [Paragraph(_p(r.intro), sub), Spacer(1, 3 * mm)]
    if r.kpis:
        cells = [[Paragraph(_p(fmt(k[1], k[2]) if k[2] != 'text' else k[1]), kv), Paragraph(_p(k[0] + (f' · {k[3]}' if k[3] else '')), kl)] for k in r.kpis]
        per = min(len(cells), 5 if wide else 4)
        grid = []
        for i in range(0, len(cells), per):
            row = cells[i:i + per]
            row += [''] * (per - len(row))
            grid.append(row)
        avail = size[0] - 30 * mm
        t = Table(grid, colWidths=[avail / per] * per)
        t.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#e8f1fe')),
                               ('LINEAFTER', (0, 0), (-2, -1), 3, colors.white), ('LINEBELOW', (0, 0), (-1, -2), 3, colors.white),
                               ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6)]))
        story += [t, Spacer(1, 4 * mm)]
    d = _chart(r, size[0] - 30 * mm)
    if d:
        story += [d, Spacer(1, 4 * mm)]
    if r.rows:
        right = {'money', 'int', 'pct', 'num', 'hours', 'minutes'}
        hd = ParagraphStyle('hd', parent=cell, fontName='Helvetica-Bold', textColor=colors.white)
        hdr = ParagraphStyle('hdr', parent=hd, alignment=TA_RIGHT)
        data = [[Paragraph(_p(c[0]), hdr if c[1] in right else hd) for c in r.cols]]
        for row in r.rows + ([r.total] if r.total else []):
            data.append([Paragraph(_p(fmt(v, k)), cellr if k in right else cell) for v, (_, k) in zip(row, r.cols)])
        avail = size[0] - 30 * mm
        weights = []
        for j, (label, k) in enumerate(r.cols):  # largeur selon le contenu réel de la colonne
            longest = max([len(w) for w in label.split()] + [len(fmt(row[j], k)) for row in (r.rows[:300] + ([r.total] if r.total else []))])
            weights.append(min(max(longest, 6), 30) + 3)
        t = Table(data, colWidths=[avail * w / sum(weights) for w in weights], repeatRows=1)
        style = [('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1747d1')), ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                 ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LINEBELOW', (0, 0), (-1, -1), 0.3, colors.HexColor('#d6e2f3')),
                 ('TOPPADDING', (0, 0), (-1, -1), 3), ('BOTTOMPADDING', (0, 0), (-1, -1), 3)]
        for i in range(2, len(data), 2):
            style.append(('BACKGROUND', (0, i), (-1, i), colors.HexColor('#f2f7ff')))
        if r.total:
            style += [('BACKGROUND', (0, len(data) - 1), (-1, len(data) - 1), colors.HexColor('#d6e5fb')),
                      ('LINEABOVE', (0, len(data) - 1), (-1, len(data) - 1), 0.8, colors.HexColor('#1747d1'))]
        t.setStyle(TableStyle(style))
        story.append(t)
    else:
        story.append(Paragraph(_p(r.empty), sub))
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


# ---------------------------------------------------------------- réponses HTTP

TYPES = {'csv': 'text/csv; charset=utf-8', 'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
         'pdf': 'application/pdf', 'zip': 'application/zip'}


def response(data, fmt_, name):
    resp = HttpResponse(data, content_type=TYPES[fmt_])
    resp['Content-Disposition'] = content_disposition_header(True, f'{name}.{fmt_}')
    resp['Cache-Control'] = 'no-store, private'
    return resp


def report_response(r, fmt_, org='Boutique nde Biso'):
    name = f'bnb-{slug(r.scope)}-{slug(r.title)}-{timezone.localdate().isoformat()}'
    if fmt_ == 'xlsx':
        return response(report_xlsx(r), 'xlsx', name)
    if fmt_ == 'pdf':
        return response(report_pdf(r, org), 'pdf', name)
    return response(csv_bytes(r.cols, r.rows, r.total), 'csv', name)


def tables_response(tables, fmt_, name, title, meta=()):
    if fmt_ == 'zip':
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            for i, (n, cols, rows) in enumerate(tables, 1):
                z.writestr(f'{i:02d}-{slug(n)}.csv', csv_bytes(cols, rows))
            z.writestr('LISEZMOI.txt', f'{title}\nExport du {timezone.localtime():%d/%m/%Y à %H:%M}.\nFichiers CSV séparés par des points-virgules, '
                                       'encodés en UTF-8 : ils s’ouvrent directement dans Excel ou LibreOffice.\n')
        return response(buf.getvalue(), 'zip', name)
    return response(xlsx_bytes([(n, c, r, None) for n, c, r in tables], title, meta), 'xlsx', name)
