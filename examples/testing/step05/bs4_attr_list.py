"""get_attribute_list("class") для тегу без class у різних версіях beautifulsoup4. Розділ «Мінімальні версії».

    python bs4_attr_list.py
"""
import bs4
from bs4 import BeautifulSoup

tag = BeautifulSoup("<p>x</p>", "html.parser").p
values = tag.get_attribute_list("class")
print("bs4", bs4.__version__, values)
try:
    print("join:", repr(" ".join(values)))
except TypeError as error:
    print("join: TypeError:", error)
print("join з if cls:", repr(" ".join(cls for cls in values if cls)))
