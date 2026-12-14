from bs4 import BeautifulSoup as B
s=B(open('g.html',encoding='utf-8'),'lxml')
for a in s.find_all('a'):
 h=a.get('href','')
 if 'http' in h: print(a.get_text(' ',strip=True)[:100],h[:300])
