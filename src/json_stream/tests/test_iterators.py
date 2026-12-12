import io
from unittest import TestCase

import json_stream
from json_stream.iterators import IterableStream


class TestIterableStream(TestCase):
    def test_read(self):
        # create some chunks of binary data
        data = (
            b"a" * io.DEFAULT_BUFFER_SIZE,
            b"b" * (io.DEFAULT_BUFFER_SIZE + 1),
            b"c" * (io.DEFAULT_BUFFER_SIZE - 1),
        )

        # stream it and check the result
        stream = IterableStream(data)
        self.assertEqual(stream.read(), b"".join(data))

    def test_read_str_chunks(self):
        # create some chunks of text data
        data_str = (
            "a" * io.DEFAULT_BUFFER_SIZE,
            "b" * (io.DEFAULT_BUFFER_SIZE + 1),
            "c" * (io.DEFAULT_BUFFER_SIZE - 1),
        )
        expected = ("".join(data_str)).encode()

        # stream it and check the result
        stream = IterableStream(data_str)
        self.assertEqual(stream.read(), expected)

    def test_read_skips_empty_chunks(self):
        self.assertEqual(IterableStream([b"", b"a", b"", b"", b"b", b""]).read(), b"ab")
        self.assertEqual(IterableStream(["", "a", "", "", "b", ""]).read(), b"ab")
        self.assertEqual(IterableStream([b"", b""]).read(), b"")

    def test_load_and_load_many_with_empty_chunks(self):
        self.assertEqual(list(json_stream.load([b"", b"", b"[1, ", b"", b"2]"])), [1, 2])
        self.assertEqual(list(json_stream.load(["", "", "[1, ", "", "2]"])), [1, 2])
        self.assertEqual(list(json_stream.load_many([b"1\n", b"", b"2\n"])), [1, 2])
        self.assertEqual(list(json_stream.load_many(["1\n", "", "2\n"])), [1, 2])
