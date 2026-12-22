"""Makes the little book "Fig" with one picture in cache/figures.json for tests/ui_figures.mjs (run with JBS_HOME set to a temporary folder)."""
import json
import cv2
import numpy as np
from bookscan.core import sample
from bookscan.imaging import pipeline as P
def main():
    p=sample.create("Fig"); P.run(p)
    pages=p.pages(); k=pages[1].key
    d=p.root/"pdf"/"Fig_figures"; d.mkdir(parents=True,exist_ok=True)
    img=np.full((600,900,3),255,np.uint8); cv2.rectangle(img,(20,20),(880,580),(0,0,0),4); cv2.putText(img,"A diagram",(300,320),cv2.FONT_HERSHEY_SIMPLEX,2,(0,0,200),4)
    cv2.imwrite(str(d/"figure001.jpg"),img)
    (p.root/"cache"/"figures.json").write_text(json.dumps([{"number":1,"part":"","page":k,"share":[0.2,0.3,0.7,0.6],"file":"Fig_figures/figure001.jpg","caption":"Abb. 1 A diagram","own":"Abb. 1","size":[900,600]}]))
    (p.root/"cache"/"science.json").write_text(json.dumps({"version":1,"blocks":[{"kind":"table","page":k,"box":[100,1500,800,1900],"number":1,"tag":"","label":"2","size":[1000,2000],"rows":[["a","b"],["1","2"]]}]}))
    cv2.imwrite(str(p.root/"cache"/"processed"/f"{k}_flat.jpg"),np.full((2000,1000,3),230,np.uint8)) if not (p.root/"cache"/"processed"/f"{k}_flat.jpg").exists() else None
    print(k)
if __name__=="__main__": main()
