"""IRIs of the RDF, RDFS, OWL, SKOS, SHACL and XSD terms the viewer knows, and helpers to recognise them."""

from __future__ import annotations


NS = {
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "owl": "http://www.w3.org/2002/07/owl#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "skos": "http://www.w3.org/2004/02/skos/core#",
    "dct": "http://purl.org/dc/terms/",
    "dc": "http://purl.org/dc/elements/1.1/",
    "dcat": "http://www.w3.org/ns/dcat#",
    "prov": "http://www.w3.org/ns/prov#",
    "foaf": "http://xmlns.com/foaf/0.1/",
    "schema": "https://schema.org/",
    "sh": "http://www.w3.org/ns/shacl#",
}


def q(curie: str) -> str:
    prefix, local = curie.split(":", 1)
    return NS[prefix] + local


RDF_TYPE = q("rdf:type")
SUBCLASS = q("rdfs:subClassOf")
EQCLASS = q("owl:equivalentClass")
INVERSE = q("owl:inverseOf")
DEFINED_BY = q("rdfs:isDefinedBy")
OWL_ONTOLOGY = q("owl:Ontology")
SYMMETRIC = q("owl:SymmetricProperty")
RDF_FIRST, RDF_REST, RDF_NIL = q("rdf:first"), q("rdf:rest"), q("rdf:nil")
OWL = lambda local: NS["owl"] + local  # noqa: E731
SUBPROP = q("rdfs:subPropertyOf")
EQPROP = q("owl:equivalentProperty")
ON_PROPERTY = q("owl:onProperty")
OWL_IMPORTS = q("owl:imports")
DATATYPE = q("rdfs:Datatype")
CLASS_POSITION_PREDS = {q("rdfs:domain"), q("rdfs:range"), q("owl:someValuesFrom"), q("owl:allValuesFrom"),
                        q("owl:onClass"), q("owl:disjointWith"), q("owl:complementOf")}
CLASS_TYPES = {q("owl:Class"), q("rdfs:Class")}
PROP_TYPES = {
    q(c) for c in (
        "rdf:Property", "owl:ObjectProperty", "owl:DatatypeProperty", "owl:AnnotationProperty",
        "owl:FunctionalProperty", "owl:InverseFunctionalProperty", "owl:TransitiveProperty",
        "owl:SymmetricProperty", "owl:AsymmetricProperty", "owl:ReflexiveProperty", "owl:IrreflexiveProperty",
    )
}
META = CLASS_TYPES | PROP_TYPES | {
    q(c) for c in (
        "owl:NamedIndividual", "owl:Ontology", "rdfs:Datatype", "rdfs:Literal", "rdf:langString",
        "owl:Restriction", "owl:AllDisjointClasses", "owl:Axiom", "rdfs:Resource",
        "rdf:nil", "rdf:List", "rdf:PlainLiteral", "rdf:XMLLiteral", "rdf:HTML", "rdf:JSON",
        "owl:real", "owl:rational", "owl:AllDifferent", "owl:AllDisjointProperties", "owl:DeprecatedClass",
        "owl:DeprecatedProperty", "owl:OntologyProperty",
    )
}
LABEL_PREDS = [q("skos:prefLabel"), q("rdfs:label"), q("dct:title"), q("dc:title")]
DEFINITION_PREDS = [q("skos:definition"), q("rdfs:comment"), q("dct:description"), q("dc:description")]


def is_meta(key: str) -> bool:
    return key in META or key.startswith(NS["xsd"])


XSD_STRING = q("xsd:string")
RDF_LANGSTRING = q("rdf:langString")
RDFS_LITERAL = q("rdfs:Literal")
DOMAIN = q("rdfs:domain")
RANGE = q("rdfs:range")
OWL_THING = q("owl:Thing")
RDFS_RESOURCE = q("rdfs:Resource")
OWL_DEPRECATED = q("owl:deprecated")
DATATYPE_PROP = q("owl:DatatypeProperty")
SH_NODE_SHAPE = q("sh:NodeShape")
SH_PROPERTY_SHAPE = q("sh:PropertyShape")
NUMERIC_TYPES = {q("xsd:" + t) for t in (
    "integer", "int", "long", "short", "byte", "decimal", "double", "float", "nonNegativeInteger",
    "positiveInteger", "negativeInteger", "nonPositiveInteger", "unsignedInt", "unsignedLong",
    "unsignedShort", "unsignedByte",
)}
KNOWN_VOCAB = tuple(NS.values()) + (
    "http://schema.org/", "http://purl.org/vocab/vann/", "http://www.w3.org/ns/org#", "http://www.w3.org/2006/time#",
    "http://qudt.org/schema/", "http://qudt.org/vocab/", "http://rdfs.org/ns/void#", "http://www.w3.org/2003/01/geo/",
    "http://purl.org/goodrelations/", "http://www.w3.org/ns/sosa/", "http://www.w3.org/ns/ssn/", "http://rdfs.org/sioc/",
    "http://www.w3.org/ns/adms#", "http://www.w3.org/ns/locn#", "http://purl.org/linked-data/cube#",
    "http://creativecommons.org/ns#", "http://www.w3.org/ns/odrl/2/", "http://www.w3.org/2006/vcard/ns#",
)


def namespace_of(iri: str) -> str:
    """IRI up to and including its last '#' or '/', e.g. 'http://ex.org/onto#'."""
    cut = max(iri.rfind("#"), iri.rfind("/"))
    return iri[:cut + 1] if cut > 0 else ""


XSD_STRING_IRI = NS["xsd"] + "string"
