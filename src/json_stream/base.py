import copy
from collections import OrderedDict, deque
from itertools import islice
from typing import Optional, Iterator, Any, Mapping, Sequence

from json_stream.tokenizer import TokenType

# module-level aliases avoid attribute lookups in the hot paths below
OPERATOR = TokenType.OPERATOR
STRING = TokenType.STRING
COLON = (OPERATOR, ":")


class TransientAccessException(Exception):
    pass


class StreamingJSONBase:
    INCOMPLETE_ERROR = "Unexpected end of file"

    @classmethod
    def factory(cls, token, token_stream, persistent):
        try:
            klass = _FACTORY[bool(persistent), token]
        except KeyError:  # pragma: no cover
            raise ValueError(f"Unknown operator {token}") from None
        return klass(token_stream)

    _persistent_children: bool

    def __init__(self, token_stream):
        self.streaming = True
        self._stream = token_stream
        self._child: Optional[StreamingJSONBase] = None
        # before the first item a comma is invalid; after it, items must be comma-separated
        self._first = True

    @property
    def tokenizer(self):
        return self._stream

    def _iter_items(self):
        load = self._load_item
        while True:
            if not self.streaming:
                return
            # finish reading the previous child (inlined read_all(): this runs once per item)
            child = self._child
            if child is not None:
                deque(child._iter_items(), maxlen=0)
                self._child = None
            try:
                item = load()
            except StopIteration:
                if self.streaming:
                    raise ValueError(self.INCOMPLETE_ERROR)
                return
            yield item

    def read_all(self):
        deque(self._iter_items(), maxlen=0)

    def _load_item(self):
        raise NotImplementedError()  # pragma: no cover

    def _find_item(self, k):
        raise NotImplementedError()  # pragma: no cover

    def _get__iter__(self):
        raise NotImplementedError()  # pragma: no cover

    def __getitem__(self, k) -> Any:
        raise NotImplementedError()  # pragma: no cover

    def __iter__(self) -> Iterator[str]:
        raise NotImplementedError()  # pragma: no cover

    def __copy__(self):
        raise copy.Error("Copying json_stream objects leads to a bad time")

    def __deepcopy__(self, memo):
        raise copy.Error("Copying json_stream objects leads to a bad time")


class PersistentStreamingJSONBase(StreamingJSONBase):
    def __init__(self, token_stream):
        super().__init__(token_stream)
        self._data = self._init_persistent_data()
        self._persistent_children = True

    def _init_persistent_data(self):
        raise NotImplementedError()  # pragma: no cover

    def transient(self):
        self._persistent_children = False
        return self

    def _stored_from(self, start):
        raise NotImplementedError()  # pragma: no cover

    def _iter_all(self):
        data = self._data
        load = self._load_item
        seen = 0
        while True:
            while seen < len(data):
                stored = self._stored_from(seen)
                seen += len(stored)
                yield from stored
            if not self.streaming:
                return
            # nothing new is stored, so read the next item (_iter_items() inlined for speed)
            child = self._child
            if child is not None:
                deque(child._iter_items(), maxlen=0)
                self._child = None
            try:
                item = load()
            except StopIteration:
                if self.streaming:
                    raise ValueError(self.INCOMPLETE_ERROR)
                return
            seen = len(data)
            yield item

    def __len__(self) -> int:
        self.read_all()
        return len(self._data)

    def __repr__(self):  # pragma: no cover
        return f"<{type(self).__name__}: {repr(self._data)}, {'STREAMING' if self.streaming else 'DONE'}>"


class TransientStreamingJSONBase(StreamingJSONBase):
    def __init__(self, token_stream):
        super().__init__(token_stream)
        self._started = False
        self._persistent_children = False

    def _iter_items(self):
        self._started = True
        return super()._iter_items()

    def __getitem__(self, k) -> Any:
        return self._find_item(k)

    def __iter__(self):
        self._check_started()
        return self._get__iter__()

    def persistent(self):
        self._check_started()
        self._persistent_children = True
        return self

    def _check_started(self):
        if self._started:
            raise TransientAccessException("Cannot restart iteration of transient JSON stream")

    def __repr__(self):  # pragma: no cover
        return f"<{type(self).__name__}: TRANSIENT, {'STREAMING' if self.streaming else 'DONE'}>"


class StreamingJSONList(StreamingJSONBase):
    INCOMPLETE_ERROR = "Unterminated list at end of file"

    def _load_item(self):
        stream = self._stream
        token_type, v = next(stream)
        if self._first:
            if token_type == OPERATOR:
                if v == ']':
                    self.streaming = False
                    raise StopIteration()
                if v not in '{[':
                    raise ValueError(f"Expecting value or ], got {v}")
            self._first = False
        else:
            if token_type != OPERATOR or v not in ',]':
                raise ValueError(f"Expecting comma or ], got {v!r}")
            if v == ']':
                self.streaming = False
                raise StopIteration()
            token_type, v = next(stream)
            if token_type == OPERATOR and v not in '{[':
                raise ValueError(f"Expecting value after comma, got {v}")
        if token_type == OPERATOR:
            self._child = v = _FACTORY[self._persistent_children, v](stream)
        return v

    def _get__iter__(self):
        return self._iter_items()


@Sequence.register
class PersistentStreamingJSONList(PersistentStreamingJSONBase, StreamingJSONList):
    def _init_persistent_data(self):
        return []

    def _stored_from(self, start):
        return self._data[start:]

    def __iter__(self):
        return self._iter_all() if self.streaming else iter(self._data)

    def _load_item(self):
        item = super()._load_item()
        self._data.append(item)
        return item

    def _find_item(self, i):
        length = len(self._data)
        for v in iter(self._iter_items()):
            length += 1
            if length > i:
                return v
        raise IndexError(f"Index {i} out of range")

    def __getitem__(self, k) -> Any:
        if isinstance(k, int) and k < 0:
            self.read_all()
            return self._data[k]
        try:
            return self._data[k]
        except IndexError:
            pass
        return self._find_item(k)


@Sequence.register
class TransientStreamingJSONList(TransientStreamingJSONBase, StreamingJSONList):
    def __init__(self, token_stream):
        super().__init__(token_stream)
        self._index = -1

    def _load_item(self):
        item = super()._load_item()
        self._index += 1
        return item

    def _find_item(self, i):
        if self._index > i:
            raise TransientAccessException(f"Index {i} already passed in this stream")
        for v in iter(self._iter_items()):
            if self._index == i:
                return v
        raise IndexError(f"Index {i} out of range")


class StreamingJSONObject(StreamingJSONBase):
    INCOMPLETE_ERROR = "Unterminated object at end of file"

    def _load_item(self):
        stream = self._stream
        token_type, k = next(stream)
        if self._first:
            if token_type == OPERATOR and k == '}':
                self.streaming = False
                raise StopIteration()
            if token_type != STRING:
                raise ValueError(f"Expecting string key or }}, got {k!r}")
            self._first = False
        else:
            if token_type != OPERATOR or k not in ',}':
                raise ValueError(f"Expecting comma or }}, got {k!r}")
            if k == '}':
                self.streaming = False
                raise StopIteration()
            token_type, k = next(stream)
            if token_type != STRING:
                raise ValueError(f"Expecting string key after comma, got {k!r}")

        if next(stream) != COLON:
            raise ValueError("Expecting :")  # pragma: no cover

        token_type, v = next(stream)
        if token_type == OPERATOR:
            try:
                klass = _FACTORY[self._persistent_children, v]
            except KeyError:
                raise ValueError(f"Unknown operator {v}") from None
            self._child = v = klass(stream)
        return k, v

    def _get__iter__(self):
        return (k for k, v in self._iter_items())

    def _find_item(self, k):
        for next_k, v in iter(self._iter_items()):
            if next_k == k:
                return v
        raise KeyError(k)

    def items(self):
        raise NotImplementedError()  # pragma: no cover

    def keys(self):
        raise NotImplementedError()  # pragma: no cover

    def values(self):
        raise NotImplementedError()  # pragma: no cover

    def get(self, k, default=None) -> Any:
        try:
            return self[k]
        except KeyError:
            return default


@Mapping.register
class PersistentStreamingJSONObject(PersistentStreamingJSONBase, StreamingJSONObject):
    def _init_persistent_data(self):
        return OrderedDict()

    def _stored_from(self, start):
        # walk back from the end, so this only costs as much as the number of new items
        stored = list(islice(reversed(self._data.items()), len(self._data) - start))
        stored.reverse()
        return stored

    def __iter__(self):
        return self.keys()

    def _load_item(self):
        k, v = super()._load_item()
        self._data[k] = v
        return k, v

    def items(self):
        return self._iter_all() if self.streaming else iter(self._data.items())

    def keys(self):
        return (k for k, v in self._iter_all()) if self.streaming else iter(self._data.keys())

    def values(self):
        return (v for k, v in self._iter_all()) if self.streaming else iter(self._data.values())

    def __getitem__(self, k) -> Any:
        try:
            return self._data[k]
        except KeyError:
            pass
        return self._find_item(k)


@Mapping.register
class TransientStreamingJSONObject(TransientStreamingJSONBase, StreamingJSONObject):
    def _find_item(self, k):
        was_started = self._started
        try:
            return super()._find_item(k)
        except KeyError:
            if was_started:
                raise TransientAccessException(
                    f"{k} not found in transient JSON stream or already passed in this stream",
                )
            raise

    def items(self):
        self._check_started()
        return self._iter_items()

    def keys(self):
        self._check_started()
        return (k for k, v in self._iter_items())

    def values(self):
        self._check_started()
        return (v for k, v in self._iter_items())


_FACTORY = {
    (True, '{'): PersistentStreamingJSONObject,
    (True, '['): PersistentStreamingJSONList,
    (False, '{'): TransientStreamingJSONObject,
    (False, '['): TransientStreamingJSONList,
}
