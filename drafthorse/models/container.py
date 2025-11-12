from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from xml.etree.ElementTree import Element as ETElement
    from .elements import Element


class Container:
    def __init__(self, child_type: type["Element"]) -> None:
        super().__init__()
        self.children: list[Any] = []
        self.child_type = child_type

    def add(self, item: Any) -> None:
        if isinstance(self.child_type, type) and not isinstance(item, self.child_type):
            raise TypeError("{} is not of type {}".format(item, self.child_type))
        self.children.append(item)

    def append_to(self, node: "ETElement") -> None:
        for child in self.children:
            child.append_to(node)

    def get_tag(self) -> str:
        return "{%s}%s" % (self.child_type.Meta.namespace, self.child_type.Meta.tag)  # type: ignore[attr-defined]

    def empty_element(self) -> "Element":
        return self.child_type()

    def add_from_etree(self, root: "ETElement", strict: bool = True) -> None:
        childel = self.empty_element()
        childel.from_etree(root, strict)
        self.add(childel)


class SimpleContainer(Container):
    def __init__(self, child_type: type[Any], namespace: str, tag: str) -> None:
        super().__init__(child_type)
        self.namespace = namespace
        self.tag = tag

    def get_tag(self) -> str:
        return "{%s}%s" % (self.namespace, self.tag)

    def empty_element(self) -> "Element":
        raise NotImplementedError()

    def set_element(self, el: "Element", child: Any) -> None:
        raise NotImplementedError()

    def append_to(self, node: "ETElement") -> None:
        for child in self.children:
            el = self.empty_element()
            self.set_element(el, child)
            el.append_to(node)

    def add_from_etree(self, root: "ETElement", strict: bool = True) -> None:
        self.add(root.text)


class CurrencyContainer(SimpleContainer):
    def empty_element(self) -> "Element":
        from .elements import CurrencyElement

        return CurrencyElement(namespace=self.namespace, tag=self.tag)

    def set_element(self, el: "Element", child: Any) -> None:
        el._amount = child[0]
        el._currency = child[1]

    def add_from_etree(self, root: "ETElement", strict: bool = True) -> None:
        self.add((root.text, root.attrib.get("currencyID")))


class IDContainer(SimpleContainer):
    def empty_element(self) -> "Element":
        from .elements import IDElement

        return IDElement(namespace=self.namespace, tag=self.tag)

    def set_element(self, el: "Element", child: Any) -> None:
        el._text = child[1]
        el._scheme_id = child[0]

    def add_from_etree(self, root: "ETElement", strict: bool = True) -> None:
        self.add((root.attrib["schemeID"], root.text))


class StringContainer(SimpleContainer):
    def empty_element(self) -> "Element":
        from .elements import StringElement

        return StringElement(namespace=self.namespace, tag=self.tag)

    def set_element(self, el: "Element", child: Any) -> None:
        el._text = child

    def add_from_etree(self, root: "ETElement", strict: bool = True) -> None:
        self.add(root.text)
