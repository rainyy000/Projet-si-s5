"""PDF documents (ReportLab): invoice, receipt, filtered invoice log."""
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import services as svc
from .adapters import agreement_terms

INK, RULE, ACCENT = colors.HexColor("#1d2433"), colors.HexColor("#c9ced6"), colors.HexColor("#1f5f4a")
_ss = getSampleStyleSheet()
H1 = ParagraphStyle("h1", parent=_ss["Title"], fontName="Helvetica-Bold", fontSize=18, alignment=0, textColor=INK, spaceAfter=2)
SMALL = ParagraphStyle("sm", parent=_ss["Normal"], fontSize=8.5, textColor=colors.HexColor("#5b6472"), leading=11)
BODY = ParagraphStyle("b", parent=_ss["Normal"], fontSize=10, textColor=INK, leading=13)


def gbp(v):
    return f"-£{abs(v):,.2f}" if v < 0 else f"£{v:,.2f}"


def _build(story, pagesize=A4):
    buf = BytesIO()
    SimpleDocTemplate(buf, pagesize=pagesize, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                      bottomMargin=16 * mm, title="London Student Living").build(story)
    return buf.getvalue()


def _table(data, widths, right_cols=(), header=True, total_row=False):
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    st = [("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 0), (-1, -1), 9),
          ("TEXTCOLOR", (0, 0), (-1, -1), INK), ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
          ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
          ("VALIGN", (0, 0), (-1, -1), "TOP")]
    if header:
        st += [("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("LINEBELOW", (0, 0), (-1, 0), 1, INK)]
    if total_row:
        st += [("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("LINEABOVE", (0, -1), (-1, -1), 1, INK)]
    for c in right_cols:
        st.append(("ALIGN", (c, 0), (c, -1), "RIGHT"))
    t.setStyle(TableStyle(st))
    return t


def _head(title, ref):
    return [Paragraph("London Student Living", SMALL), Paragraph(title, H1), Paragraph(ref, SMALL), Spacer(1, 8 * mm)]


def invoice_pdf(invoice) -> bytes:
    t = agreement_terms(invoice.schedule_line.agreement)
    paid = svc.effective_allocated(invoice)
    bal = invoice.total_amount - paid
    line = invoice.schedule_line
    story = _head(f"Invoice {invoice.invoice_number}", f"Issued {invoice.issued_at:%d %b %Y}  ·  Due {invoice.due_date:%d %b %Y}")
    story += [Paragraph(f"<b>Billed to:</b> {invoice.student}", BODY),
              Paragraph(f"<b>Accommodation:</b> {t.unit_label}", BODY),
              Paragraph(f"<b>Period covered:</b> {line.period_start:%d %b %Y} to {line.period_end:%d %b %Y}", BODY),
              Spacer(1, 6 * mm)]
    rows = [["Description", "Charged", "Amount"]] + [
        [Paragraph(l.line_label, BODY), "Separately" if l.charged_separately else "Included", gbp(l.line_amount)]
        for l in invoice.lines.all()] + [["Total", "", gbp(invoice.total_amount)]]
    story.append(_table(rows, [100 * mm, 30 * mm, 40 * mm], right_cols=(2,), total_row=True))
    story.append(Spacer(1, 5 * mm))
    summ = [["Payments applied", gbp(paid)], ["Outstanding balance", gbp(bal)]]
    story.append(_table(summ, [130 * mm, 40 * mm], right_cols=(1,), header=False, total_row=True))
    allocs = invoice.allocations.filter(payment__reversal__isnull=True).select_related("payment")
    if allocs:
        story += [Spacer(1, 6 * mm), Paragraph("Payments received", BODY)]
        story.append(_table([["Date", "Receipt", "Amount"]] + [
            [f"{a.payment.payment_date:%d %b %Y}", a.payment.receipt.receipt_number, gbp(a.allocated_amount)] for a in allocs],
            [50 * mm, 80 * mm, 40 * mm], right_cols=(2,)))
    story += [Spacer(1, 10 * mm),
              Paragraph("Any security deposit is held in a separate ledger and is not part of this invoice.", SMALL)]
    return _build(story)


def receipt_pdf(payment) -> bytes:
    rev = getattr(payment, "reversal", None)
    story = _head(f"Receipt {payment.receipt.receipt_number}", f"Issued {payment.receipt.issued_at:%d %b %Y}")
    story += [Paragraph(f"<b>Received from:</b> {payment.student}", BODY),
              Paragraph(f"<b>Payment date:</b> {payment.payment_date:%d %b %Y}", BODY),
              Paragraph(f"<b>Method:</b> {payment.get_payment_method_display()}"
                        + (f"  ·  <b>Reference:</b> {payment.reference}" if payment.reference else ""), BODY),
              Spacer(1, 6 * mm)]
    rows = [["Applied to", "Amount"]] + [[a.invoice.invoice_number, gbp(a.allocated_amount)] for a in payment.allocations.select_related("invoice")]
    credit = svc.payment_unallocated(payment)
    if credit > 0:
        rows.append(["Unallocated credit", gbp(credit)])
    rows.append(["Total received", gbp(payment.amount)])
    story.append(_table(rows, [130 * mm, 40 * mm], right_cols=(1,), total_row=True))
    if rev:
        story += [Spacer(1, 8 * mm), Paragraph(f"<b>REVERSED</b> on {rev.reversed_at:%d %b %Y}: {rev.reversal_reason}", BODY)]
    return _build(story)


def invoice_list_pdf(invoices, title="Invoice log", filters_text="") -> bytes:
    story = _head(title, filters_text or "All invoices")
    rows = [["Invoice", "Student", "Due", "Status", "Total", "Paid", "Balance"]]
    tot = [0, 0, 0]
    for i in invoices:
        rows.append([i.invoice_number, Paragraph(str(i.student), BODY), f"{i.due_date:%d %b %Y}",
                     i.get_invoice_status_display(), gbp(i.total_amount), gbp(i.effective_paid), gbp(i.balance)])
        tot = [tot[0] + i.total_amount, tot[1] + i.effective_paid, tot[2] + i.balance]
    rows.append(["Total", "", "", "", gbp(tot[0]), gbp(tot[1]), gbp(tot[2])])
    story.append(_table(rows, [28 * mm, 62 * mm, 28 * mm, 30 * mm, 26 * mm, 26 * mm, 26 * mm], right_cols=(4, 5, 6), total_row=True))
    return _build(story, landscape(A4))
