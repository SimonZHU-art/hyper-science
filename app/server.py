import os
import uvicorn
from app.main import create_app

if __name__=='__main__':
    # Single process + loopback is a deliberate prototype boundary. This entry
    # point never binds a network interface or starts arbitrary user code.
    os.environ['LANGSMITH_TRACING']='false'
    port=int(os.environ.get('HYPER_SCIENCE_PORT','8765'))
    uvicorn.run(create_app(),host='127.0.0.1',port=port,workers=1,log_level='info')
