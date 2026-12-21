#!/usr/bin/env python3
import json,sys
def main():
 p=sys.argv[1] if len(sys.argv)>1 else '-'; d=json.load(sys.stdin if p=='-' else open(p)); e=[]
 if d.get('canvas')!={'w':1080,'h':1920,'fps':30}: e.append('canvas 1080x1920 30fps requis')
 if d.get('hook',{}).get('first_word_s',9)>0.3: e.append('premier mot >0.3s')
 if not 9<=d.get('hook',{}).get('words_0_3s',0)<=11: e.append('mots 0-3s hors 9-11')
 if d.get('shake',{}).get('max_per_30s',9)>3: e.append('shakes >3/30s')
 print(json.dumps({'ok':not e,'errors':e})); return 0 if not e else 1
if __name__=='__main__': raise SystemExit(main())
