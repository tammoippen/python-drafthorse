import collections
import sys
import xml.etree.cElementTree as ET
from collections import OrderedDict
from datetime import datetime, date
from decimal import Decimal
from typing import Any, Optional, TYPE_CHECKING

from drafthorse.utils import validate_xml

from . import NS_UDT
from .container import Container
from .fields import Field

if TYPE_CHECKING:
    from xml.etree.ElementTree import Element as ETElement


class BaseElementMeta(type):
    @classmethod
    def __prepare__(cls, name: str, bases: tuple[type, ...], **kwds: Any) -> OrderedDict[str, Any]:  # type: ignore[override]
        del name, bases, kwds
        return collections.OrderedDict()

    def __new__(mcls, name: str, bases: tuple[type, ...], attrs: dict[str, Any]) -> type:
        cls = super(BaseElementMeta, mcls).__new__(mcls, name, bases, attrs)
        fields: list[Field] = list(cls._fields) if hasattr(cls, "_fields") else []  # type: ignore[attr-defined]
        for attr, obj in attrs.items():
            if isinstance(obj, Field):
                obj.__set_name__(cls, attr)
                fields.append(obj)
        cls._fields = fields  # type: ignore[attr-defined]
        return cls


class Element(metaclass=BaseElementMeta):
    _fields: list[Field]

    def __init__(self, **kwargs: Any) -> None:
        self.required: bool = kwargs.get("required", False)
        self._data: OrderedDict[str, Any] = OrderedDict(
            [
                (f.name, f.initialize() if f.default or f.required else None)
                for f in self._fields
            ]
        )
        for k, v in kwargs.items():
            setattr(self, k, v)

    def _etree_node(self) -> "ETElement":
        node = ET.Element(self.get_tag())
        if hasattr(self, "Meta") and hasattr(self.Meta, "attributes"):
            for k, v in self.Meta.attributes.items():
                node.set(k, v)
        return node

    def to_etree(self) -> "ETElement":
        node = self._etree_node()
        for _, v in self._data.items():
            if v is not None:
                v.append_to(node)
        return node

    def get_tag(self) -> str:
        return "{%s}%s" % (self.Meta.namespace, self.Meta.tag)  # type: ignore[attr-defined]

    def is_empty(self, el: "ETElement") -> bool:
        return not list(el) and not el.text

    def append_to(self, node: "ETElement") -> None:
        el = self.to_etree()
        if self.required or not self.is_empty(el):
            node.append(el)

    def serialize(self, schema: str = "FACTUR-X_BASIC") -> bytes:
        """
        Create XML from ZUGFeRD data model
        :param schema: XML schema
        :return: ZUGFeRD XML
        """
        xml = ET.tostring(self.to_etree(), "utf-8")

        return validate_xml(xml, schema)

    def __setattr__(self, key: str, value: Any) -> None:
        if (
            not hasattr(self, key)
            and not key.startswith("_")
            and key not in ("required",)
        ):
            raise AttributeError(
                f"Element {type(self)} has no attribute '{key}'. If you set it, it would not be included in the output."
            )
        super().__setattr__(key, value)

    def from_etree(self, root: "ETElement", strict: bool = True) -> "Element":
        if (
            hasattr(self, "Meta")
            and hasattr(self.Meta, "namespace")
            and root.tag != "{%s}%s" % (self.Meta.namespace, self.Meta.tag)
        ):
            raise TypeError(
                "Invalid XML, found tag {} where {} was expected".format(
                    root.tag, "{%s}%s" % (self.Meta.namespace, self.Meta.tag)
                )
            )
        field_index: dict[str, tuple[str, Any]] = {}
        for field in self._fields:
            element = getattr(self, field.name)
            field_index[element.get_tag()] = (field.name, element)
        for child in root:
            if child.tag == ET.Comment:  # type: ignore[comparison-overlap]
                continue
            if child.tag in field_index:
                name, _childel = field_index[child.tag]
                if isinstance(getattr(self, name), Container):
                    getattr(self, name).add_from_etree(child, strict)
                else:
                    getattr(self, name).from_etree(child, strict)
            elif strict:
                raise TypeError("Unknown element {}".format(child.tag))
        return self

    @classmethod
    def parse(cls, xmlinput: bytes, strict: bool = True) -> "Element":
        from lxml import etree

        root = etree.fromstring(xmlinput)
        return cls().from_etree(root, strict)


class StringElement(Element):
    def __init__(self, namespace: str, tag: str, text: str = "") -> None:
        super().__init__()
        self._namespace = namespace
        self._tag = tag
        self._text = text
        self._set_on_input = False

    def __repr__(self) -> str:
        return "<{}: {}>".format(type(self).__name__, str(self))

    def __str__(self) -> str:
        return str(self._text)

    def is_empty(self, el: "ETElement") -> bool:
        return super().is_empty(el) and not self._set_on_input

    def get_tag(self) -> str:
        return "{%s}%s" % (self._namespace, self._tag)

    def to_etree(self) -> "ETElement":
        node = self._etree_node()
        node.text = self._text
        return node

    def from_etree(self, root: "ETElement", strict: bool = True) -> "StringElement":
        self._text = root.text or ""
        self._set_on_input = True
        return self


class DecimalElement(StringElement):
    def __init__(self, namespace: str, tag: str, value: Optional[Decimal] = None) -> None:
        super().__init__(namespace, tag)
        self._value = value

    def to_etree(self) -> "ETElement":
        node = self._etree_node()
        node.text = str(self._value) if self._value is not None else ""
        return node

    def __str__(self) -> str:
        return str(self._value)

    def from_etree(self, root: "ETElement", strict: bool = True) -> "DecimalElement":
        if root.text:
            self._value = Decimal(root.text)
        self._set_on_input = True
        return self


class QuantityElement(StringElement):
    def __init__(self, namespace: str, tag: str, amount: str = "", unit_code: str = "") -> None:
        super().__init__(namespace, tag)
        self._amount = amount
        self._unit_code = unit_code

    def to_etree(self) -> "ETElement":
        node = self._etree_node()
        node.text = str(self._amount)
        node.attrib["unitCode"] = self._unit_code
        return node

    def __str__(self) -> str:
        return "{} {}".format(self._amount, self._unit_code)

    def from_etree(self, root: "ETElement", strict: bool = True) -> "QuantityElement":
        if root.text:
            self._amount = str(Decimal(root.text))
        self._unit_code = root.attrib["unitCode"]
        self._set_on_input = True
        return self


class CurrencyElement(StringElement):
    def __init__(self, namespace: str, tag: str, amount: str = "", currency: Optional[str] = None) -> None:
        super().__init__(namespace, tag)
        self._amount = amount
        self._currency = currency

    def to_etree(self) -> "ETElement":
        node = self._etree_node()
        node.text = str(self._amount)
        if self._currency is not None:
            node.attrib["currencyID"] = self._currency
        elif "currencyID" in node.attrib:
            del node.attrib["currencyID"]
        return node

    def from_etree(self, root: "ETElement", strict: bool = True) -> "CurrencyElement":
        if root.text:
            self._amount = str(Decimal(root.text))
        self._currency = root.attrib.get("currencyID") or None
        self._set_on_input = True
        return self

    def __str__(self) -> str:
        return "{} {}".format(self._amount, self._currency)


class ClassificationElement(StringElement):
    def __init__(self, namespace: str, tag: str, text: str = "", list_id: str = "", list_version_id: str = "") -> None:
        super().__init__(namespace, tag)
        self._text = text
        self._list_id = list_id
        self._list_version_id = list_version_id

    def to_etree(self) -> "ETElement":
        node = self._etree_node()
        node.text = self._text
        node.attrib["listID"] = self._list_id
        node.attrib["listVersionID"] = self._list_version_id
        return node

    def from_etree(self, root: "ETElement", strict: bool = True) -> "ClassificationElement":
        if root.text:
            self._text = root.text
        self._list_id = root.attrib["listID"]
        self._list_version_id = root.attrib["listVersionID"]
        self._set_on_input = True
        return self

    def __str__(self) -> str:
        return "{} ({} {})".format(self._text, self._list_id, self._list_version_id)


class BinaryObjectElement(StringElement):
    def __init__(self, namespace: str, tag: str, text: str = "", filename: str = "", mime_code: str = "") -> None:
        super().__init__(namespace, tag)
        self._mime_code = mime_code
        self._filename = filename
        self._text = text

    def to_etree(self) -> "ETElement":
        node = self._etree_node()
        node.attrib["mimeCode"] = self._mime_code
        node.attrib["filename"] = self._filename
        node.text = self._text
        return node

    def from_etree(self, root: "ETElement", strict: bool = True) -> "BinaryObjectElement":
        self._mime_code = root.attrib["mimeCode"]
        self._filename = root.attrib["filename"]
        self._text = root.text or ""
        self._set_on_input = True
        return self

    def __str__(self) -> str:
        return "{} ({} {})".format(self._text, self._filename, self._mime_code)


class AgencyIDElement(StringElement):
    def __init__(self, namespace: str, tag: str, text: str = "", scheme_id: str = "") -> None:
        super().__init__(namespace, tag)
        self._text = text
        self._scheme_id = scheme_id

    def to_etree(self) -> "ETElement":
        node = self._etree_node()
        node.text = self._text
        node.attrib["schemeAgencyID"] = self._scheme_id
        return node

    def from_etree(self, root: "ETElement", strict: bool = True) -> "AgencyIDElement":
        self._text = root.text or ""
        self._scheme_id = root.attrib["schemeAgencyID"]
        self._set_on_input = True
        return self

    def __str__(self) -> str:
        return "{} ({})".format(self._text, self._scheme_id)


class IDElement(StringElement):
    def __init__(self, namespace: str, tag: str, text: str = "", scheme_id: str = "") -> None:
        super().__init__(namespace, tag)
        self._text = text
        self._scheme_id = scheme_id

    def to_etree(self) -> "ETElement":
        node = self._etree_node()
        node.text = self._text
        if self._scheme_id != "":
            node.attrib["schemeID"] = self._scheme_id
        return node

    def from_etree(self, root: "ETElement", strict: bool = True) -> "IDElement":
        self._text = root.text or ""
        try:
            self._scheme_id = root.attrib["schemeID"]
        except Exception:
            self._scheme_id = ""
        self._set_on_input = True
        return self

    def __str__(self) -> str:
        return "{} ({})".format(self._text, self._scheme_id)


class DateTimeElement(StringElement):
    def __init__(
        self, namespace: str, tag: str, value: Optional[date] = None, format: str = "102", date_time_namespace: str = NS_UDT
    ) -> None:
        super().__init__(namespace, tag)
        self._value = value
        self._format = format
        self._date_time_namespace = date_time_namespace

    def to_etree(self) -> "ETElement":
        t = self._etree_node()
        node = ET.Element("{%s}%s" % (self._date_time_namespace, "DateTimeString"))
        if self._value:
            if self._format == "102":
                node.text = self._value.strftime("%Y%m%d")
            elif self._format == "616":
                node.text = self._value.strftime("%G%V")
            node.attrib["format"] = self._format
            t.append(node)
        return t

    def from_etree(self, root: "ETElement", strict: bool = True) -> "DateTimeElement":
        if len(root) != 1:
            raise TypeError("Date containers should have one child")
        if root[0].tag != "{%s}%s" % (self._date_time_namespace, "DateTimeString"):
            if strict:
                raise TypeError("Tag %s not recognized" % root[0].tag)
            else:
                return self
        self._format = root[0].attrib["format"]
        if self._format == "102" and root[0].text:
            self._value = datetime.strptime(root[0].text, "%Y%m%d").date()
        elif self._format == "616" and root[0].text:
            self._value = datetime.strptime(root[0].text + "1", "%G%V%u").date()
        elif strict:
            raise TypeError(
                "Date format %s cannot be parsed" % root[0].attrib["format"]
            )
        self._set_on_input = True
        return self

    def __str__(self) -> str:
        return "{}".format(self._value)


class DirectDateTimeElement(StringElement):
    def __init__(self, namespace: str, tag: str, value: Optional[datetime] = None) -> None:
        super().__init__(namespace, tag)
        self._value = value

    def to_etree(self) -> "ETElement":
        t = self._etree_node()
        if self._value:
            t.text = self._value.strftime("%Y-%m-%dT%H:%M:%S")
        return t

    def from_etree(self, root: "ETElement", strict: bool = True) -> "DirectDateTimeElement":
        try:
            if root.text:
                self._value = datetime.strptime(root.text, "%Y-%m-%dT%H:%M:%S")
        except Exception:
            self._value = None
        self._set_on_input = True
        return self

    def __str__(self) -> str:
        return "{}".format(self._value)


class IndicatorElement(StringElement):
    def __init__(self, namespace: str, tag: str, value: Optional[bool] = None) -> None:
        super().__init__(namespace, tag)
        self._value = value

    def get_tag(self) -> str:
        return "{%s}%s" % (self._namespace, self._tag)

    def to_etree(self) -> "ETElement":
        t = self._etree_node()
        if self._value is None:
            return t
        node = ET.Element("{%s}%s" % (NS_UDT, "Indicator"))
        node.text = str(self._value).lower()
        t.append(node)
        return t

    def __str__(self) -> str:
        return "{}".format(self._value)

    def from_etree(self, root: "ETElement", strict: bool = True) -> "IndicatorElement":
        if len(root) != 1:
            raise TypeError("Indicator containers should have one child")
        if root[0].tag != "{%s}%s" % (NS_UDT, "Indicator"):
            raise TypeError("Tag %s not recognized" % root[0].tag)
        self._value = root[0].text == "true"
        self._set_on_input = True
        return self
