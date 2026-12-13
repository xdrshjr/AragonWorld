import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import actors, environment, buildings, town
for module in [actors, buildings, environment, town]:
    module.build()
