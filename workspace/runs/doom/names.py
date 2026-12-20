from cut import *
changes=[l.replace("Xcốt","Sờ Cốt").replace("Rít Rích Chợt","Riết Rích Chợt") for l in lines() if "Xcốt" in l or "Rít Rích Chợt" in l]
Path("names.txt").write_text("\n".join(changes),encoding="utf8")
