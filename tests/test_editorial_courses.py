import sqlite3
import unittest

from intelligence import production_courses as courses


class CourseInputs(unittest.TestCase):
    def setUp(self):
        self.c=sqlite3.connect(":memory:")
        self.c.row_factory=sqlite3.Row
        self.addCleanup(self.c.close)
        self.c.executescript(courses.SCHEMA)
        self.data={"title":"隔离课程测试","direction":"用自己的资料学习文档检索","keywords":["RAG","检索","RAG"],
                   "source_url":"https://example.org/internal/course?unit=rag"}

    def test_empty_create_update_archive_and_preserve_stable_id(self):
        self.assertEqual(courses.listing(self.c),{"items":[]})
        course=courses.save(self.c,self.data)
        self.assertEqual(course["keywords"],["RAG","检索"])
        with self.assertRaisesRegex(ValueError,"已经登记"):
            courses.save(self.c,self.data)
        after=courses.save(self.c,{"active":False},course["id"])
        self.assertEqual(after["id"],course["id"])
        self.assertFalse(courses.listing(self.c)["items"][0]["active"])
        self.assertEqual(after["direction"],self.data["direction"])
        with self.assertRaises(LookupError):
            courses.save(self.c,self.data,"unknown")

    def test_fields_and_shareable_source(self):
        for change in ({"keywords":"RAG"},{"keywords":[]},{"title":" "},{"active":"true"},
                       {"source_url":"http://example.org/?signature=example"},{"source_url":"javascript:void(0)"},
                       {"source_url":"https://example.org/?token=example"},
                       {"source_url":"https://user:secret@example.org/course"},{"source_url":False}):
            with self.subTest(fields=list(change)),self.assertRaises(ValueError):
                courses.save(self.c,dict(self.data,**change))
        self.assertEqual(courses.listing(self.c)["items"],[])

    def test_optional_source_create_update_archive_and_deduplicate(self):
        for variant in ({}, {"source_url":""}, {"source_url":None}, {"source_url":" \t\n"}):
            with self.subTest(source=variant):
                self.c.execute("DELETE FROM dashboard_course")
                data={k:v for k,v in self.data.items() if k!="source_url"}
                course=courses.save(self.c,dict(data,**variant))
                self.assertEqual(course["source_url"],"")
                for duplicate in ({}, {"source_url":""}, {"source_url":None}):
                    with self.assertRaisesRegex(ValueError,"已经登记"):
                        courses.save(self.c,dict(data,**duplicate))
                changed=courses.save(self.c,{"direction":"更新后的方向"},course["id"])
                self.assertEqual(changed["source_url"],"")
                after=courses.save(self.c,{"active":False},course["id"])
                self.assertEqual(after["id"],course["id"])
                self.assertEqual(after["direction"],"更新后的方向")
                self.assertFalse(after["active"])
                self.assertEqual(len(courses.listing(self.c)["items"]),1)

    def test_clear_source_and_reject_unsafe_update(self):
        course=courses.save(self.c,self.data)
        for source in ("https://example.org/?signature=example", "javascript:void(0)"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                courses.save(self.c,{"source_url":source},course["id"])
        self.assertEqual(courses.listing(self.c)["items"][0]["source_url"],self.data["source_url"])
        courses.save(self.c,{k:v for k,v in self.data.items() if k!="source_url"})
        with self.assertRaisesRegex(ValueError,"已经登记"):
            courses.save(self.c,{"source_url":" "},course["id"])
        after=courses.save(self.c,{"title":"更新后无链接课程","source_url":" "},course["id"])
        self.assertEqual(after["source_url"],"")
