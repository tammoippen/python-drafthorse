import logging
import os
from typing import Optional, Union

logger = logging.getLogger("drafthorse")


def validate_xml(xmlout: bytes, schema: Optional[str]) -> bytes:
    try:
        from lxml import etree
    except ImportError:
        logger.warning("Could not validate output as LXML is not installed.")
        return xmlout
    schema_obj: Optional[etree.XMLSchema] = None
    if schema is not None:
        if schema.startswith("FACTUR-X_"):
            schema = schema.replace("FACTUR-X_", "Factur-X_1.0.07_")
            schema = schema.replace("BASIC-WL", "BASICWL")
        schema_obj = etree.XMLSchema(
            file=os.path.join(os.path.dirname(__file__), "schema", schema + ".xsd")
        )
    parser = etree.XMLParser(schema=schema_obj)
    xml_root = etree.fromstring(xmlout, parser)

    return etree.tostring(  # type: ignore[return-value]
        xml_root, pretty_print=True, xml_declaration=True, encoding="UTF-8"
    )
