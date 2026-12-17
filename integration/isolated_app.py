import os
import tempfile
from pathlib import Path
scratch = tempfile.TemporaryDirectory()
root = Path(scratch.name)
os.environ.update(MILVUS_ENDPOINT=str(root/'web.db'),EMB_BACKEND='hash',BACKEND_MOCK_KB='0')
import build_kb
from backend import main
main.CORPUS_DIR=root
main.kb_bridge.REPO_ROOT=root
build_kb.CORPUS=root
(root/'seed.txt').write_text('学生可以在讨论前列出各自需要的学习时间。'*6)
build_kb.build()
app=main.app
