import io, os, zipfile, re
from pathlib import Path
from xml.sax.saxutils import escape
from .model import subject, sections, email, summary, fmt
from .storage import file
from PIL import Image, ImageOps

def pictures(d):
    for a in d['attachments']:
        if a['kind']!='Photo':continue
        name,mime,raw=file(d['id'],a['id'])
        try:
            im=ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert('RGB')
            im.thumbnail((1500,1500));b=io.BytesIO();im.save(b,'JPEG',quality=86);b.seek(0)
            yield a['caption'] or name,b,im.size
        except Exception:continue
def logos():
    path=Path(os.getenv('SERV_LOGO_DIR') or Path(__file__).parent/'logos')
    return [path/n for n in ('essex.png','stork.png','housing.png')]
def pdf(d):
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image as RLImage, KeepTogether, PageBreak
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib import colors
    from reportlab.lib.utils import ImageReader
    out=io.BytesIO();doc=SimpleDocTemplate(out,pagesize=(612,792),leftMargin=46,rightMargin=46,topMargin=83,bottomMargin=64)
    styles=getSampleStyleSheet();body=ParagraphStyle('servbody',parent=styles['BodyText'],fontName='Helvetica',fontSize=10,leading=14,spaceAfter=5)
    head=ParagraphStyle('servhead',parent=styles['Heading2'],fontSize=14,leading=18,textColor=colors.HexColor('#173252'),spaceBefore=12)
    navy=colors.HexColor('#173252')
    def p(x,style=body):return Paragraph(escape(str(x)).replace('\n','<br/>'),style)
    logo=logos()
    def page(c,dd):
        c.setFillColor(navy)
        if logo[0].exists():c.drawImage(ImageReader(str(logo[0])),46,735,130,38,preserveAspectRatio=True,anchor='w',mask='auto')
        else:c.setFont('Helvetica-Bold',13);c.drawString(46,751,d['property'][:78])
        c.setFont('Helvetica',9);c.drawRightString(566,735,'SERV • '+d['status'])
        c.setStrokeColor(colors.HexColor('#D6DFE8'));c.line(46,724,566,724)
        for path,x in zip(logo[1:],(46,515)):
            if path.exists():c.drawImage(ImageReader(str(path)),x,23,51,24,preserveAspectRatio=True,mask='auto')
        c.setFont('Helvetica',8);c.drawCentredString(306,35,'Stork Property Management  |  Page '+str(dd.page))
    story=[p(subject(d),styles['Title']),p('Date: '+d['date']+'  |  Prepared by: '+d['manager']+'  |  '+d['priority']),p('Requested: '+fmt(d['requested'])+'  |  Total project cost: '+fmt(summary(d)['total']),head)]
    for title,content in sections(d):
        story.append(p(title,head))
        for line in content.split('\n'):story.append(p(line) if line else Spacer(1,5))
    warnings=summary(d)['warnings']
    if warnings:
        story.append(p('Pending confirmations',head));story.extend(p('• '+w) for w in warnings)
    photos=list(pictures(d))
    if photos:
        story.extend([PageBreak(),p('Photographic evidence',head)])
        for i,(caption,b,(w,h)) in enumerate(photos,1):
            scale=min(490/w,280/h);story.append(KeepTogether([RLImage(b,width=w*scale,height=h*scale),p(f'Photo {i}: '+caption),Spacer(1,10)]))
    doc.build(story,onFirstPage=page,onLaterPages=page);return out.getvalue()
def docx(d):
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor
    doc=Document();style=doc.styles['Normal'];style.font.name='Arial';style.font.size=Pt(11)
    sec=doc.sections[0];sec.top_margin=Inches(.85);sec.bottom_margin=Inches(.75)
    logo=logos()
    if logo[0].exists():sec.header.paragraphs[0].add_run().add_picture(str(logo[0]),width=Inches(1.7))
    else:sec.header.paragraphs[0].text=d['property']
    footer=sec.footer.paragraphs[0]
    if logo[1].exists():footer.add_run().add_picture(str(logo[1]),width=Inches(.8))
    footer.add_run('   Stork Property Management   ')
    if logo[2].exists():footer.add_run().add_picture(str(logo[2]),width=Inches(.5))
    doc.add_heading(subject(d),0);doc.add_paragraph(f"Date: {d['date']} | Prepared by: {d['manager']} | {d['priority']}")
    doc.add_paragraph('Requested: '+fmt(d['requested'])+' | Total project cost: '+fmt(summary(d)['total']))
    for title,content in sections(d):
        doc.add_heading(title,1)
        for line in content.split('\n'):
            if line:doc.add_paragraph(line)
    if summary(d)['warnings']:
        doc.add_heading('Pending confirmations',1)
        for w in summary(d)['warnings']:doc.add_paragraph(w,style='List Bullet')
    for i,(caption,b,(w,h)) in enumerate(pictures(d),1):
        if i==1:doc.add_page_break();doc.add_heading('Photographic evidence',1)
        doc.add_picture(b,width=Inches(min(6,3.5*w/h)));doc.add_paragraph(f'Photo {i}: '+caption)
    out=io.BytesIO();doc.save(out);return out.getvalue()
def package(d):
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('SERV.pdf',pdf(d));z.writestr('SERV.docx',docx(d));z.writestr('SERV-email.txt',subject(d)+'\n\n'+email(d))
        for i,a in enumerate(d['attachments'],1):
            name,mime,raw=file(d['id'],a['id']);z.writestr(f'Attachments/{i:02d}_{name}',raw)
    return out.getvalue()
