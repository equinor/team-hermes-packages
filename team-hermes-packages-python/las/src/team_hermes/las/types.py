from typing import NotRequired, TypedDict


class LasHeaderItem(TypedDict):
    mnemonic: str
    unit: str
    value: str
    description: str
    format: NotRequired[str]
    association: NotRequired[str]


LasHeaderSection = dict[str, LasHeaderItem]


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


LasSections = dict[str, LasHeaderSection]


class LasVersionSection(TypedDict, total=False):
    version: LasHeaderSection


class LasWellSection(TypedDict, total=False):
    well: LasHeaderSection
