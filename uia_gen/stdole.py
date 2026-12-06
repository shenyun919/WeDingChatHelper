from enum import IntFlag

import comtypes.gen._00020430_0000_0000_C000_000000000046_0_2_0 as __wrapper_module__
from comtypes.gen._00020430_0000_0000_C000_000000000046_0_2_0 import (
    Library, Unchecked, IUnknown, IEnumVARIANT, OLE_COLOR, EXCEPINFO,
    OLE_XPOS_CONTAINER, Default, OLE_XSIZE_HIMETRIC, _check_version,
    OLE_YPOS_HIMETRIC, CoClass, Gray, OLE_YSIZE_HIMETRIC,
    OLE_OPTEXCLUSIVE, OLE_XPOS_HIMETRIC, FONTNAME, DISPPARAMS,
    OLE_XSIZE_CONTAINER, HRESULT, OLE_XPOS_PIXELS, FONTUNDERSCORE,
    IPictureDisp, FontEvents, _lcid, VgaColor, FONTSIZE, StdPicture,
    DISPPROPERTY, Picture, VARIANT_BOOL, FONTBOLD, OLE_YPOS_PIXELS,
    OLE_XSIZE_PIXELS, dispid, DISPMETHOD, IDispatch, GUID,
    OLE_ENABLEDEFAULTBOOL, OLE_CANCELBOOL, FONTITALIC, Color, BSTR,
    COMMETHOD, typelib_path, Checked, IFontEventsDisp, Monochrome,
    IFont, StdFont, IFontDisp, FONTSTRIKETHROUGH, OLE_YPOS_CONTAINER,
    OLE_YSIZE_CONTAINER, IPicture, OLE_HANDLE, Font, OLE_YSIZE_PIXELS
)


class OLE_TRISTATE(IntFlag):
    Unchecked = 0
    Checked = 1
    Gray = 2


class LoadPictureConstants(IntFlag):
    Default = 0
    Monochrome = 1
    VgaColor = 2
    Color = 4


__all__ = [
    'Library', 'Unchecked', 'LoadPictureConstants', 'OLE_YPOS_PIXELS',
    'OLE_XSIZE_PIXELS', 'OLE_COLOR', 'OLE_ENABLEDEFAULTBOOL',
    'OLE_CANCELBOOL', 'OLE_XPOS_CONTAINER', 'FONTITALIC', 'Color',
    'Default', 'OLE_XSIZE_HIMETRIC', 'typelib_path', 'Checked',
    'IFontEventsDisp', 'OLE_YPOS_HIMETRIC', 'Monochrome', 'IFont',
    'Gray', 'OLE_YSIZE_HIMETRIC', 'StdFont', 'OLE_OPTEXCLUSIVE',
    'OLE_XPOS_HIMETRIC', 'IFontDisp', 'FONTNAME', 'FONTSTRIKETHROUGH',
    'OLE_XSIZE_CONTAINER', 'OLE_XPOS_PIXELS', 'OLE_TRISTATE',
    'OLE_YPOS_CONTAINER', 'OLE_YSIZE_CONTAINER', 'FONTUNDERSCORE',
    'IPictureDisp', 'FontEvents', 'VgaColor', 'FONTSIZE',
    'StdPicture', 'IPicture', 'Picture', 'OLE_HANDLE', 'Font',
    'FONTBOLD', 'OLE_YSIZE_PIXELS'
]

