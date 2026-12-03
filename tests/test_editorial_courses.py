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
                       {"source_url":"http://example.org/?signature=example"},{"source_url":"javascript:void(0)"}):
            with self.subTest(fields=list(change)),self.assertRaises(ValueError):
                courses.save(self.c,dict(self.data,**change))
        self.assertEqual(courses.listing(self.c)["items"],[])
