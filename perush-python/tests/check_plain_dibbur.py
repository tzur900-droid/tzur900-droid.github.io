"""python3 tests/check_plain_dibbur.py : דיבור אינו מתארך על מילים שנקבעו רגילות."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from perush import shas
c = [{"tokens": [["קשיא", True], ["הלכתא", "dh"], ["אהלכתא", "dh"], ['ל"ק', False], ["בקלא", False], ["דלא", False], ["פסיק", False]], "dh_len": 3},
     {"tokens": [["חזר", True], ["וכנס", "dh"], ["החזירה", False]], "dh_len": 2}]
shas.plain_dibbur("יבמות", c, [1, 1])
assert c[0]["dh_len"] == 1 and c[0]["tokens"][1][1] is False
assert c[1]["dh_len"] == 2 and c[1]["tokens"][1][1] == "dh"
print("תקין")
