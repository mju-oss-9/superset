import sys
from pathlib import Path

# PYTHONPATH 설정 없이 pytest만으로 src 패키지를 불러올 수 있게 한다.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
