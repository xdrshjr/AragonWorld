import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import actors, environment, buildings, town, interior
for module in [actors, buildings, environment, town, interior]:
    module.build()
