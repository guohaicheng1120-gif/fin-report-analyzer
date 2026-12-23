import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

# 测试环境：独立的 SQLite 数据库与存储目录，不调用大模型
os.environ["DATABASE_URL"] = "sqlite:///./data/test.db"
os.environ["LOCAL_STORAGE_DIR"] = "./data/test_uploads"
os.environ["LLM_API_KEY"] = ""
os.environ["USE_CELERY"] = "false"
