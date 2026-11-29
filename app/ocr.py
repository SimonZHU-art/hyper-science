"""Page-by-page local OCR with a separate checked transcription."""
from functools import lru_cache
from importlib.metadata import version
from io import BytesIO
import json
from pathlib import Path
from threading import Lock
import time

from pydantic import Field

from app.embeddings import file_hash
from app.evidence import local_source_key
from app.schemas import StrictModel
from app.serialization import canonical, digest


MODELS={
    'Det':('PP-OCRv6_det_small.onnx','090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f'),
    'Cls':('ch_ppocr_mobile_v2.0_cls_mobile.onnx','e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c'),
    'Rec':('PP-OCRv6_rec_small.onnx','6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884'),
}
OCR_LOCK=Lock()


class OcrRequest(StrictModel):
    page: int = Field(ge=1,le=100)


class OcrReview(StrictModel):
    draft_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    text: str = Field(min_length=1,max_length=60000)
    confirmed_against_page: bool


@lru_cache(maxsize=1)
def ocr_engine():
    try:
        import rapidocr
    except (ImportError,OSError) as exc:
        raise ValueError('本机尚未安装扫描件 OCR 组件') from exc
    root=Path(rapidocr.__file__).parent/'models'
    params={'Global.log_level':'warning','EngineConfig.onnxruntime.intra_op_num_threads':2,
            'EngineConfig.onnxruntime.inter_op_num_threads':1}
    for stage,(name,sha) in MODELS.items():
        path=root/name
        if not path.is_file() or file_hash(path)!=sha:
            raise ValueError('OCR 本机模型缺失或指纹不匹配')
        params[stage+'.model_path']=str(path)
    return rapidocr.RapidOCR(params=params)


def render_pdf_page(content,number):
    try:
        import pypdfium2
    except (ImportError,OSError) as exc:
        raise ValueError('本机尚未安装扫描件 OCR 组件') from exc
    with pypdfium2.PdfDocument(content) as pdf:
        page=pdf[number-1]
        try:
            width,height=page.get_size()
            if min(width,height)<=0:
                raise ValueError('原始 PDF 页尺寸无效')
            scale=min(3,2000/max(width,height))
            bitmap=page.render(scale=scale)
            try:
                return bitmap.to_pil().convert('RGB')
            finally:
                bitmap.close()
        finally:
            page.close()


def recognize_pdf_page(content,number):
    try:
        import onnxruntime
    except (ImportError,OSError) as exc:
        raise ValueError('本机尚未安装扫描件 OCR 组件') from exc
    if not OCR_LOCK.acquire(blocking=False):
        raise ValueError('已有扫描页正在识别，请稍后重试')
    try:
        engine=ocr_engine()
        image=render_pdf_page(content,number)
        result=engine(image)
    finally:
        OCR_LOCK.release()
    if not result.txts:
        raise ValueError('扫描页未识别到可校对文本')
    lines=[]
    for text,score,box in zip(result.txts,result.scores,result.boxes,strict=True):
        if text.strip():
            points=[[round(float(x)/image.width,5),round(float(y)/image.height,5)] for x,y in box]
            lines.append({'text':text,'confidence':round(float(score),5),'page_region':points})
    if not lines:
        raise ValueError('扫描页未识别到可校对文本')
    return {'provider':'RapidOCR','version':version('rapidocr'),'renderer':version('pypdfium2'),
            'runtime':onnxruntime.__version__,
            'model_fingerprints':{name:sha for name,sha in MODELS.values()},'lines':lines,
            'text':'\n'.join(item['text'] for item in lines)[:60000]}


class OcrWorkspace:
    def init_ocr(self):
        self.db.executescript('''CREATE TABLE IF NOT EXISTS research_page_transcriptions(
            project TEXT NOT NULL,source TEXT NOT NULL,page INTEGER NOT NULL,state TEXT NOT NULL,
            payload TEXT NOT NULL,sha256 TEXT NOT NULL,created REAL NOT NULL,PRIMARY KEY(project,source,page,state));''')

    def _ocr_records(self,project,sid):
        records={}
        for row in self.db.execute('''SELECT page,state,payload,sha256,created FROM research_page_transcriptions
                                      WHERE project=? AND source=? ORDER BY page,state''',(project,sid)):
            data=json.loads(row['payload'])
            if digest(data)!=row['sha256']:
                raise ValueError('OCR 记录指纹不一致')
            records.setdefault(row['page'],{'page':row['page']})[row['state']]={**data,'sha256':row['sha256'],'created':row['created']}
        return list(records.values())

    def _ocr_source_page(self,project,sid,page,*,content=False):
        source=self.source(project,sid,include_content=content)
        original_pages=[item for item in source['pages'] if item.get('reading_scope') in ('pdf_text','text_unavailable')]
        if source['mime']!='application/pdf' or not 1<=page<=len(original_pages):
            raise ValueError('请选择原始 PDF 中的有效页码')
        if local_source_key(source) in self.excluded_evidence(project):
            raise ValueError('请先恢复此材料的证据使用范围')
        if original_pages[page-1]['text'].strip():
            raise ValueError('此页已有可提取的 PDF 文本')
        return source

    def draft_page_ocr(self,project,sid,page):
        source=self._ocr_source_page(project,sid,page,content=True)
        if any(record['page']==page for record in source['ocr_pages']):
            return self.source(project,sid)
        result=recognize_pdf_page(source['content'],page)
        payload={**result,'source_sha256':source['sha256'],'page':page}
        with self.lab.tx():
            self._ocr_source_page(project,sid,page)
            inserted=self.db.execute('INSERT OR IGNORE INTO research_page_transcriptions VALUES (?,?,?,?,?,?,?)',
                (project,sid,page,'draft',canonical(payload),digest(payload),time.time())).rowcount
            if inserted:self.event(project,'evidence.ocr_drafted',{'source_id':sid,'page':page,'sha256':digest(payload)})
        return self.source(project,sid)

    def scanned_page_image(self,project,sid,page):
        source=self._ocr_source_page(project,sid,page,content=True)
        if not OCR_LOCK.acquire(blocking=False):
            raise ValueError('已有扫描页正在识别，请稍后重试')
        try:
            image=render_pdf_page(source['content'],page)
            buffer=BytesIO()
            image.save(buffer,format='PNG')
            return buffer.getvalue()
        finally:
            OCR_LOCK.release()

    def confirm_page_ocr(self,project,sid,page,body):
        text=body['text'].strip()
        if not text or not body['confirmed_against_page']:
            raise ValueError('请对照原始页面校对识别文本')
        with self.lab.tx():
            source=self._ocr_source_page(project,sid,page)
            record=next((item for item in source['ocr_pages'] if item['page']==page),None)
            if not record or record.get('reviewed') or record['draft']['sha256']!=body['draft_sha256']:
                raise ValueError('OCR 文本没有可校对的当前草稿，请刷新材料')
            locator=f'第{page}页 · OCR'
            payload={'text':text,'locator':locator,'page':page,'draft_sha256':body['draft_sha256'],
                     'source_sha256':source['sha256'],'actor':'local-researcher','reading_scope':'ocr_reviewed'}
            self.db.execute('INSERT INTO research_page_transcriptions VALUES (?,?,?,?,?,?,?)',
                (project,sid,page,'reviewed',canonical(payload),digest(payload),time.time()))
            self.db.execute('INSERT INTO research_text VALUES (?,?,?,?)',(text,sid,project,locator))
            self.event(project,'evidence.ocr_reviewed',{'source_id':sid,'page':page,'sha256':digest(payload)})
            self.trigger_new_material(project,sid)
        return self.source(project,sid)
