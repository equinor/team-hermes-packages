from typing import NotRequired, TypedDict


class LasHeaderItem(TypedDict):
    mnemonic: str
    unit: str
    value: str
    description: str
    format: NotRequired[str]
    association: NotRequired[str]


type LasHeaderSection = dict[str, LasHeaderItem]


class LasMetaHeaders(TypedDict):
    file: str
    content_type: str
    file_type: str
    well: LasHeaderSection
    version: LasHeaderSection
    other: NotRequired[str]


class LasSectionMeta(TypedDict):
    curves: LasHeaderSection
    headers: LasMetaHeaders
