"""Proteção local por DPAPI do Windows, vinculada ao usuário do serviço."""
import base64
import ctypes
from ctypes import wintypes


class Blob(ctypes.Structure):
    _fields_=[('cbData',wintypes.DWORD),('pbData',ctypes.POINTER(ctypes.c_ubyte))]


def _transformar(dados,proteger):
    buffer=ctypes.create_string_buffer(dados)
    origem=Blob(len(dados),ctypes.cast(buffer,ctypes.POINTER(ctypes.c_ubyte)))
    destino=Blob()
    api=ctypes.WinDLL('crypt32',use_last_error=True)
    func=api.CryptProtectData if proteger else api.CryptUnprotectData
    if not func(ctypes.byref(origem),None,None,None,None,1,ctypes.byref(destino)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:return ctypes.string_at(destino.pbData,destino.cbData)
    finally:
        liberar=ctypes.WinDLL('kernel32',use_last_error=True).LocalFree
        liberar.argtypes=[ctypes.c_void_p];liberar.restype=ctypes.c_void_p
        liberar(ctypes.cast(destino.pbData,ctypes.c_void_p))


def proteger(chave):return base64.b64encode(_transformar(chave.encode('utf-8'),True)).decode('ascii')
def revelar(blob):return _transformar(base64.b64decode(blob),False).decode('utf-8')
