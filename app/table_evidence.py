"""Table rows with original column labels and source-local positions."""
from app.evidence import normalized_text


def checked_columns(headers, rows):
    """A cell can be attributed only to a distinct, positionally known header."""
    return (bool(headers) and all(header.strip() for header in headers)
            and len({normalized_text(header) for header in headers})==len(headers)
            and bool(rows) and all(len(row)==len(headers) for row in rows))


def table_row_spans(prefix,headers,rows,*,scope,label='',caption='',notes_locator=None):
    spans=[]
    for position,row in enumerate(rows,1):
        if not any(cell.strip() for cell in row):
            continue
        text=' | '.join(f'{header}: {value}' for header,value in zip(headers,row,strict=True) if value.strip())
        spans.append({'locator':f'{prefix} · 第{position}行','text':text,'reading_scope':scope,
            'table_row':{'label':label,'caption':caption,'row':position,'columns':headers,'values':row,
                         'notes_locator':notes_locator}})
    return spans
