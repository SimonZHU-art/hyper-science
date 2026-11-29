"""Review grid extraction and manual tables against the immutable PDF page."""
from importlib.metadata import version
from io import BytesIO
import json
import time
from typing import Annotated

from pydantic import Field

from app.evidence import local_source_key, normalized_text
from app.ocr import OCR_LOCK, render_pdf_page
from app.schemas import StrictModel
from app.serialization import canonical, digest
from app.table_evidence import checked_columns, table_row_spans


Cell = Annotated[str,Field(max_length=260)]


class PdfTableReview(StrictModel):
    source_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    label: str = Field(min_length=1,max_length=160)
    notes: str = Field(default='',max_length=1800)
    headers: list[Cell] = Field(min_length=2,max_length=16)
    rows: list[list[Cell]] = Field(min_length=1,max_length=64)
    draft_sha256: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$')
    draft_number: int | None = Field(default=None,ge=1,le=5)
    confirmed_against_page: bool


def extract_pdf_table_drafts(content,page):
    try:
        import pdfplumber
        from pdfminer.pdfparser import PDFSyntaxError
    except (ImportError,OSError) as exc:
        raise ValueError('本机尚未安装表格提取组件，可对照原件手工录入') from exc
    drafts=[]
    try:
        with pdfplumber.open(BytesIO(content),pages=[page]) as pdf:
            if not pdf.pages:
                raise ValueError('原件中没有可提取的指定页面')
            for number,table in enumerate(pdf.pages[0].find_tables()[:5],1):
                cells=table.extract()
                if 2<=len(cells)<=65 and all(2<=len(row)<=16 and all(
                    item is None or len(item)<=260 for item in row
                ) for row in cells):
                    drafts.append({'number':number,'bbox':[round(value,2) for value in table.bbox],'cells':cells})
    except PDFSyntaxError as exc:
        raise ValueError('无法提取此 PDF 的表格，可对照原件手工录入') from exc
    return {'extractor':'pdfplumber','extractor_version':version('pdfplumber'),'tables':drafts}


class PdfTableWorkspace:
    def init_pdf_tables(self):
        self.db.executescript('''CREATE TABLE IF NOT EXISTS research_pdf_tables(
            project TEXT NOT NULL,source TEXT NOT NULL,page INTEGER NOT NULL,seq INTEGER NOT NULL,
            payload TEXT NOT NULL,sha256 TEXT NOT NULL,created REAL NOT NULL,
            PRIMARY KEY(project,source,page,seq));''')

    def _pdf_table_records(self,project,sid):
        records={}
        for row in self.db.execute('''SELECT page,seq,payload,sha256,created FROM research_pdf_tables
            WHERE project=? AND source=? ORDER BY page,seq''',(project,sid)):
            body=json.loads(row['payload'])
            if digest(body)!=row['sha256']:
                raise ValueError('表格记录指纹异常')
            item={**body,'sha256':row['sha256'],'created':row['created'],'seq':row['seq']}
            record=records.setdefault(row['page'],{'page':row['page'],'reviews':[]})
            if row['seq']==0:
                record['draft']=item
            else:
                record['reviews'].append(item)
        return list(records.values())

    def _pdf_table_page(self,project,sid,page,*,content=False):
        source=self.source(project,sid,include_content=content)
        if source['mime']!='application/pdf' or not any(
            item['locator']==f'第{page}页' for item in source['pages']
        ):
            raise ValueError('请选择原始 PDF 中的有效页码')
        if local_source_key(source) in self.excluded_evidence(project):
            raise ValueError('请先恢复此材料的证据使用范围')
        return source

    def pdf_table_page_image(self,project,sid,page):
        source=self._pdf_table_page(project,sid,page,content=True)
        if not OCR_LOCK.acquire(blocking=False):
            raise ValueError('已有 PDF 页面正在渲染，请稍后重试')
        try:
            buffer=BytesIO()
            render_pdf_page(source['content'],page).save(buffer,format='PNG')
            return buffer.getvalue()
        finally:
            OCR_LOCK.release()

    def draft_pdf_tables(self,project,sid,page):
        source=self._pdf_table_page(project,sid,page,content=True)
        if any(row['page']==page and row.get('draft') for row in source['pdf_tables']):
            return self.source(project,sid)
        draft=extract_pdf_table_drafts(source['content'],page)
        payload={**draft,'source_sha256':source['sha256'],'page':page}
        with self.lab.tx():
            self._pdf_table_page(project,sid,page)
            wrote=self.db.execute('INSERT OR IGNORE INTO research_pdf_tables VALUES (?,?,?,?,?,?,?)',
                (project,sid,page,0,canonical(payload),digest(payload),time.time())).rowcount
            if wrote:
                self.event(project,'evidence.pdf_tables_drafted',{'source_id':sid,'page':page,'sha256':digest(payload)})
        return self.source(project,sid)

    def confirm_pdf_table(self,project,sid,page,body):
        headers,rows=body['headers'],body['rows']
        if not body['confirmed_against_page'] or not checked_columns(headers,rows):
            raise ValueError('请核对原始页，填写不同列名，并逐行保留相同列数')
        if not any(any(cell.strip() for cell in row) for row in rows):
            raise ValueError('请登记至少一行可引用的表格数据')
        if bool(body['draft_sha256'])!=bool(body['draft_number']):
            raise ValueError('表格草稿位置不完整，请重新打开材料')
        payload={key:value for key,value in body.items() if key!='confirmed_against_page'}
        payload.update(page=page,actor='local-researcher')
        signature=digest(payload)
        with self.lab.tx():
            source=self._pdf_table_page(project,sid,page)
            if body['source_sha256']!=source['sha256']:
                raise ValueError('PDF 原件版本已变化，请重新核对')
            record=next((row for row in source['pdf_tables'] if row['page']==page),{})
            saved=record.get('reviews',[])
            if any(row['sha256']==signature for row in saved):
                return source
            draft=record.get('draft') or {}
            if body['draft_sha256'] and (body['draft_sha256']!=draft.get('sha256') or
                not any(table['number']==body['draft_number'] for table in draft.get('tables',[]))):
                raise ValueError('表格草稿位置不完整，请重新打开材料')
            if any(normalized_text(row['label'])==normalized_text(body['label']) or (
                body['draft_number'] and row['draft_number']==body['draft_number']
            ) for row in saved):
                raise ValueError('当前页已保存该表格的核对记录')
            seq=len(saved)+1
            self.db.execute('INSERT INTO research_pdf_tables VALUES (?,?,?,?,?,?,?)',
                (project,sid,page,seq,canonical(payload),signature,time.time()))
            for span in self._pdf_table_spans(page,seq,payload):
                self.db.execute('INSERT INTO research_text VALUES (?,?,?,?)',(span['text'],sid,project,span['locator']))
            self.event(project,'evidence.pdf_table_reviewed',{'source_id':sid,'page':page,'sha256':signature})
            self.trigger_new_material(project,sid)
        return self.source(project,sid)

    @staticmethod
    def _pdf_table_spans(page,seq,payload):
        prefix=f'第{page}页 · 已核对表格 {seq}'
        notes=payload['notes']
        locator=prefix+' · 脚注' if notes else None
        spans=table_row_spans(prefix,payload['headers'],payload['rows'],scope='pdf_table_reviewed',
                             label=payload['label'],notes_locator=locator)
        if notes:
            spans.append({'locator':locator,'reading_scope':'pdf_table_note','text':notes})
        return spans
