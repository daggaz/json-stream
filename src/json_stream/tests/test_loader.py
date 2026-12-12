import copy
import json
from io import BytesIO, StringIO

from json_stream import load, to_standard_types, visit
from json_stream.base import (
    TransientAccessException,
    PersistentStreamingJSONObject,
    TransientStreamingJSONList,
    TransientStreamingJSONObject,
    PersistentStreamingJSONList,
)
from json_stream.tests import JSONLoadTestCase


class TestLoader(JSONLoadTestCase):
    def test_load_without_json_value(self):
        for persistent in (False, True):
            for text in ('', ' \t\r\n'):
                sources = [
                    StringIO(text), BytesIO(text.encode()),
                    [text], [text.encode()],
                    list(text), [char.encode() for char in text],
                ]
                for source in sources:
                    with self.subTest(persistent=persistent, text=text, source=source):
                        with self.assertRaisesRegex(ValueError, 'No JSON value found'):
                            load(source, persistent=persistent)

    def test_load_empty_object(self):
        obj = {}
        self._test_object(obj, persistent=True)
        self._test_object(obj, persistent=False)

    def test_load_object(self):
        obj = {"a": 1, "b": None, "c": True}
        self._test_object(obj, persistent=True)
        self._test_object(obj, persistent=False)

    def test_load_object_binary(self):
        obj = {"a": 1, "b": None, "c": True}
        self._test_object(obj, persistent=True, binary=True)
        self._test_object(obj, persistent=False, binary=True)

    def test_load_object_get_persistent(self):
        json_str = '{"a": 1, "b": null, "c": true}'

        # Access in order
        data = load(StringIO(json_str), persistent=True)
        self.assertEqual(data['a'], 1)
        self.assertEqual(data['b'], None)
        self.assertEqual(data['c'], True)
        with self.assertRaises(KeyError):
            _ = data['d']

        # Access out of order
        data = load(StringIO(json_str), persistent=True)
        self.assertEqual(data['b'], None)
        self.assertEqual(data['a'], 1)
        self.assertEqual(data['c'], True)
        with self.assertRaises(KeyError):
            _ = data['d']

        # Access with key error first order
        data = load(StringIO(json_str), persistent=True)
        with self.assertRaises(KeyError):
            _ = data['d']
        self.assertEqual(data['a'], 1)
        self.assertEqual(data['b'], None)
        self.assertEqual(data['c'], True)

    def test_load_object_views_after_partial_read_persistent(self):
        json_str = '{"a": 1, "b": 2, "c": 3}'
        for method, expected in (
            ('keys', ['a', 'b', 'c']),
            ('values', [1, 2, 3]),
            ('items', [('a', 1), ('b', 2), ('c', 3)]),
        ):
            with self.subTest(method=method):
                data = load(StringIO(json_str), persistent=True)
                self.assertEqual(data['b'], 2)  # reads 'a' and 'b' into the cache
                self.assertListEqual(list(getattr(data, method)()), expected)

    def test_load_object_get_transient(self):
        json_str = '{"a": 1, "b": null, "c": true}'

        # Access in order
        data = load(StringIO(json_str), persistent=False)
        self.assertEqual(data['a'], 1)
        self.assertEqual(data['b'], None)
        self.assertEqual(data['c'], True)
        with self.assertRaises(TransientAccessException):
            _ = data['d']

        # Access out of order
        data = load(StringIO(json_str), persistent=False)
        self.assertEqual(data['b'], None)
        with self.assertRaises(TransientAccessException):
            _ = data['a']
        with self.assertRaises(TransientAccessException):
            _ = data['c']  # stream was exhausted in search for 'a'
        with self.assertRaises(TransientAccessException):
            _ = data['d']  # don't know if this was a key error or was in the past

        # Access with key error first order
        data = load(StringIO(json_str), persistent=False)
        with self.assertRaises(KeyError):
            _ = data['d']
        with self.assertRaises(TransientAccessException):
            _ = data['a']  # stream was exhausted in search for 'd'

    def test_load_empty_list(self):
        obj = []
        self._test_list(obj, persistent=True)
        self._test_list(obj, persistent=False)

    def test_load_list(self):
        obj = [1, True, ""]
        self._test_list(obj, persistent=True)
        self._test_list(obj, persistent=False)

    def test_load_list_get_persistent(self):
        json_str = '[1, true, ""]'

        # Access in order
        data = load(StringIO(json_str), persistent=True)
        self.assertEqual(data[0], 1)
        self.assertTrue(data[1])
        self.assertEqual(data[2], "")
        with self.assertRaises(IndexError):
            _ = data[3]

        # Access out of order
        data = load(StringIO(json_str), persistent=True)
        self.assertTrue(data[1])
        self.assertEqual(data[0], 1)
        self.assertEqual(data[2], "")
        with self.assertRaises(IndexError):
            _ = data[3]

    def test_load_list_negative_index_persistent(self):
        json_str = '[1, true, ""]'

        # Access before any items have been read
        data = load(StringIO(json_str), persistent=True)
        self.assertEqual(data[-1], "")
        self.assertEqual(data[-3], 1)
        with self.assertRaises(IndexError):
            _ = data[-4]

        # Access after a partial read
        data = load(StringIO(json_str), persistent=True)
        self.assertTrue(data[1])
        self.assertEqual(data[-1], "")
        self.assertEqual(data[-3], 1)
        with self.assertRaises(IndexError):
            _ = data[-4]

    def test_load_list_slice_persistent(self):
        expected = [0, 1, 2, 3, 4]
        json_str = json.dumps(expected)
        bounds = (None, -7, -5, -3, -1, 0, 1, 2, 4, 5, 7)
        for start in bounds:
            for stop in bounds:
                for step in (None, 1, 2, -1, -2):
                    s = slice(start, stop, step)
                    for already_read in range(len(expected) + 1):
                        with self.subTest(slice=s, already_read=already_read):
                            data = load(StringIO(json_str), persistent=True)
                            if already_read:
                                _ = data[already_read - 1]
                            self.assertEqual(data[s], expected[s])
                            # the rest of the list is still there
                            self.assertEqual(list(data), expected)

    def test_load_list_slice_persistent_reads_lazily(self):
        data = load(StringIO('[0, 1, 2, 3, 4]'), persistent=True)
        self.assertEqual(data[:2], [0, 1])
        self.assertEqual(data[3:0:-1], [3, 2, 1])
        self.assertTrue(data.streaming)
        self.assertEqual(data[1:], [1, 2, 3, 4])
        self.assertFalse(data.streaming)

    def test_load_list_slice_persistent_zero_step(self):
        data = load(StringIO('[0, 1, 2]'), persistent=True)
        with self.assertRaises(ValueError):
            _ = data[::0]
        self.assertEqual(list(data), [0, 1, 2])

    def test_load_list_negative_index_and_slice_transient(self):
        json_str = '[1, true, ""]'
        for key in (-1, slice(1, None), slice(None, 2)):
            for already_read in (False, True):
                with self.subTest(key=key, already_read=already_read):
                    data = load(StringIO(json_str), persistent=False)
                    if already_read:
                        self.assertEqual(data[0], 1)
                    with self.assertRaises(TransientAccessException):
                        _ = data[key]
                    # the stream was not consumed
                    self.assertEqual(data[2], "")

    def test_load_list_get_transient(self):
        json_str = '[1, true, ""]'

        # Access in order
        data = load(StringIO(json_str), persistent=False)
        self.assertEqual(data[0], 1)
        self.assertTrue(data[1])
        self.assertEqual(data[2], "")
        with self.assertRaises(IndexError):
            _ = data[3]

        # Access out of order
        data = load(StringIO(json_str), persistent=False)
        self.assertTrue(data[1])
        with self.assertRaises(TransientAccessException):
            _ = data[0]
        self.assertEqual(data[2], "")
        with self.assertRaises(IndexError):
            _ = data[3]

    def test_load_nested_persistent(self):
        json_str = '{"count": 3, "results": ["a", "b", {}]}'
        data = load(StringIO(json_str), persistent=True)
        self.assertIsInstance(data, PersistentStreamingJSONObject)
        results = data['results']
        self.assertIsInstance(results, PersistentStreamingJSONList)
        self.assertEqual(results[0], 'a')
        self.assertEqual(results[1], 'b')
        self.assertIsInstance(results[2], PersistentStreamingJSONObject)
        self.assertEqual(len(results), 3)
        self.assertEqual(len(results[2]), 0)
        self.assertEqual(len(data), 2)
        self.assertEqual(data["count"], 3)

    def test_load_nested_transient(self):
        json_str = '{"count": 3, "results": ["a", "b", "c"]}'
        data = load(StringIO(json_str), persistent=False)
        self.assertIsInstance(data, TransientStreamingJSONObject)
        results = data['results']
        self.assertIsInstance(results, TransientStreamingJSONList)
        self.assertEqual(list(results), ['a', 'b', 'c'])

    def test_load_nested_transient_first_list_item_object(self):
        json_str = '[{"a": 4}, "b", "c"]'
        data = load(StringIO(json_str), persistent=False)
        self.assertIsInstance(data, TransientStreamingJSONList)
        items = iter(data)
        item = next(items)
        self.assertIsInstance(item, TransientStreamingJSONObject)
        self.assertDictEqual({"a": 4}, dict(item.items()))
        self.assertEqual(list(items), ['b', 'c'])

    def test_load_nested_transient_first_list_item_list(self):
        json_str = '[["a"], "b", "c"]'
        data = load(StringIO(json_str), persistent=False)
        self.assertIsInstance(data, TransientStreamingJSONList)
        items = iter(data)
        item = next(items)
        self.assertIsInstance(item, TransientStreamingJSONList)
        self.assertListEqual(["a"], list(item))
        self.assertEqual(list(items), ['b', 'c'])

    def test_not_copiable(self):
        json_str = '[["a"], "b", "c"]'
        with self.assertRaisesRegex(copy.Error, "^Copying json_stream objects leads to a bad time$"):
            copy.copy(load(StringIO(json_str)))
        with self.assertRaisesRegex(copy.Error, "^Copying json_stream objects leads to a bad time$"):
            copy.deepcopy(load(StringIO(json_str)))

    def test_transient_to_persistent(self):
        json_str = '{"results": [{"x": 1, "y": 3}, {"y": 4, "x": 2}]}'
        xs = iter((1, 2))
        ys = iter((3, 4))

        data = load(StringIO(json_str))  # data is a transient dict-like object
        self.assertIsInstance(data, TransientStreamingJSONObject)

        results = data['results']
        self.assertIsInstance(results, TransientStreamingJSONList)

        # iterate transient list, but produce persistent items
        for result in results.persistent():
            # result is a persistent dict-like object
            self.assertIsInstance(result, PersistentStreamingJSONObject)
            x = next(xs)
            y = next(ys)
            self.assertEqual(result['x'], x)
            self.assertEqual(result['y'], y)  # would error on second result without .persistent()
            self.assertEqual(result['x'], x)  # would error without .persistent()

    def test_persistent_to_transient(self):
        json_str = """{"a": 1, "x": ["long", "list", "I", "don't", "want", "in", "memory"], "b": 2}"""
        data = load(StringIO(json_str), persistent=True).transient()
        self.assertIsInstance(data, PersistentStreamingJSONObject)

        self.assertEqual(data["a"], 1)
        list_ = data["x"]
        self.assertIsInstance(list_, TransientStreamingJSONList)
        self.assertEqual(data["b"], 2)
        self.assertEqual(data["b"], 2)  # would error if data was transient
        with self.assertRaisesRegex(TransientAccessException, "Index 0 already passed in this stream"):
            _ = list_[0]  # cannot access transient list

    def test_primitives(self):
        primitives = (
            ("null", None),
            ("true", True),
            ("false", False),
            ("123", 123),
            ("12.3", 12.3),
            ('"string"', "string"),
        )
        for primitive, expected in primitives:
            result = load(StringIO(primitive))
            self.assertEqual(expected, result)

    def test_unterminated_list(self):
        with self.assertRaisesRegex(ValueError, "Unterminated list at end of file"):
            load(StringIO('[')).read_all()
        with self.assertRaisesRegex(ValueError, "Unterminated list at end of file"):
            load(StringIO('[1')).read_all()
        with self.assertRaisesRegex(ValueError, "Unterminated list at end of file"):
            load(StringIO('[1,')).read_all()

    def test_unterminated_object(self):
        with self.assertRaisesRegex(ValueError, "Unterminated object at end of file"):
            load(StringIO('{')).read_all()
        with self.assertRaisesRegex(ValueError, "Unterminated object at end of file"):
            load(StringIO('{"x"')).read_all()
        with self.assertRaisesRegex(ValueError, "Unterminated object at end of file"):
            load(StringIO('{"x":')).read_all()
        with self.assertRaisesRegex(ValueError, "Unterminated object at end of file"):
            load(StringIO('{"x": 1')).read_all()
        with self.assertRaisesRegex(ValueError, "Unterminated object at end of file"):
            load(StringIO('{"x": 1,')).read_all()

    def test_invalid_object_value(self):
        for json_str in ('{"a": ]}', '{"a": ,}', '{"a": :}', '{"a": }'):
            for persistent in (True, False):
                with self.subTest(json_str=json_str, persistent=persistent):
                    with self.assertRaises(ValueError):
                        load(StringIO(json_str), persistent=persistent).read_all()

    def test_separators(self):
        # https://github.com/daggaz/json-stream/issues/55
        invalid = (
            ('[1 2]', "Expecting comma or \\], got 2"),
            ('[3[4]]', "Expecting comma or \\], got '\\['"),
            ('[{}{}]', "Expecting comma or \\], got '{'"),
            ('[1 "a"]', "Expecting comma or \\], got 'a'"),
            ('[,1]', "Expecting value or \\], got ,"),
            ('[,]', "Expecting value or \\], got ,"),
            ('[1,,2]', "Expecting value after comma, got ,"),
            ('[1,]', "Expecting value after comma, got \\]"),
            ('[1:2]', "Expecting comma or \\], got ':'"),
            ('[[1 2]]', "Expecting comma or \\], got 2"),
            ('{"a": 1 "b": 2}', "Expecting comma or }, got 'b'"),
            ('{"a": 1 {}}', "Expecting comma or }, got '{'"),
            ('{,"a": 1}', "Expecting string key or }, got ','"),
            ('{"a": 1,}', "Expecting string key after comma, got '}'"),
            ('{"a": 1,,"b": 2}', "Expecting string key after comma, got ','"),
            ('{1: 2}', "Expecting string key or }, got 1"),
            ('{"a": [1 2]}', "Expecting comma or \\], got 2"),
        )
        for json_str, message in invalid:
            for persistent in (True, False):
                with self.subTest(json_str=json_str, persistent=persistent):
                    with self.assertRaisesRegex(ValueError, message):
                        to_standard_types(load(StringIO(json_str), persistent=persistent))
            with self.subTest(json_str=json_str, visit=True):
                with self.assertRaisesRegex(ValueError, message):
                    visit(StringIO(json_str), lambda item, path: None)

        valid = ('[]', '[1]', '[1, 2, 3]', '[[], {}, [1, [2]], {"a": {}}]', '{}', '{"a": 1}',
                 '{"a": 1, "b": [1, 2], "c": {"d": null}}', ' [ 1 , 2 ] ', '{ "a" : 1 , "b" : 2 }')
        for json_str in valid:
            for persistent in (True, False):
                with self.subTest(json_str=json_str, persistent=persistent):
                    self.assertEqual(json.loads(json_str),
                                     to_standard_types(load(StringIO(json_str), persistent=persistent)))

    def test_unicode(self):
        data = json.dumps('Ä')
        result = load(StringIO(data))
        self.assertEqual(result, 'Ä')

    def test_non_bmp_unicode(self):
        data = json.dumps('𝄞')
        result = load(StringIO(data))
        self.assertEqual(result, '𝄞')
