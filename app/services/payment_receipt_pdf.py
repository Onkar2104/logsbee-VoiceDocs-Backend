from io import BytesIO
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

def render_receipt(receipt, reversed_at=None):
    s = receipt.snapshot
    out = BytesIO()
    styles = getSampleStyleSheet()
    def p(value, style="BodyText"):
        return Paragraph(escape(str(value or "—")), styles[style])
    def money(value):
        return "INR " + str(value)
    story = [p(s["organization"], "Title"), p("Payment receipt", "Heading1")]
    if reversed_at:
        story.append(p("REVERSED PAYMENT — NOT A VALID PAYMENT ACKNOWLEDGEMENT", "Heading2"))
    for label, value in [
        ("Receipt number", receipt.receipt_number), ("Client", s["client_name"]),
        ("Payment date", s["payment_date"]), ("Issued at (UTC)", s["issued_at"]),
        ("Payment method", s["method"]), ("Reference", s.get("reference")),
        ("Amount received", money(s["amount"]))]:
        story.append(p(label + ": " + str(value or "—")))
    story.extend([Spacer(1, 16), p("Payment allocations", "Heading2")])
    rows = [[p("Particulars"), p("Amount")]]
    for a in s["allocations"]:
        rows.append([p(a["type"].title()+": "+a["title"]), p(money(a["amount"]))])
    rows.extend([[p("Unallocated credit"), p(money(s["unallocated_amount"]))],
                 [p("Total received"), p(money(s["amount"]))]])
    table = Table(rows, colWidths=[320, 150], repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#E8EDF4")),
        ("VALIGN",(0,0),(-1,-1),"TOP"),("LINEBELOW",(0,0),(-1,-1),0.4,colors.lightgrey),
        ("TOPPADDING",(0,0),(-1,-1),8),("BOTTOMPADDING",(0,0),(-1,-1),8)]))
    story.extend([table, Spacer(1,16), p("Outstanding balance at issuance: "+money(s["outstanding_at_issue"]), "Heading2"),
        p("Computer-generated payment acknowledgement. Not a tax invoice.")])
    SimpleDocTemplate(out,pagesize=A4,rightMargin=48,leftMargin=48,topMargin=48,bottomMargin=48,title="Payment receipt").build(story)
    return out.getvalue()
