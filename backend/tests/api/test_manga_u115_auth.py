"""隔离存储配置、会话与 HTTP，验证 115 云书架扫码及刷新。"""

from contextlib import nullcontext
from threading import Lock
from unittest.mock import Mock, call

from app.api.endpoints import manga_u115
from app.modules.filemanager.module import FileManagerModule
from app.modules.filemanager.storages import u115


def test_u115_device_login_and_refresh(monkeypatch):
    """通过云书架入口及存储动作分发验证直连扫码、过期刷新及旧动作退役。"""
    pan = object.__new__(u115.U115Pan)
    pan._auth_state = {}
    pan._token_lock = Lock()
    pan._configuration_scope = Mock(return_value=nullcontext(Mock()))
    pan.get_config = Mock(return_value={})
    config = {}
    pan.get_conf = Mock(return_value=config)
    pan.set_config = config.update
    http = pan._request_utils = Mock()
    monkeypatch.setattr(u115, 'get_runtime_setting', {'U115_APP_ID': 'test-app'}.__getitem__)
    http.post_res.side_effect = [
        Mock(**{'json.return_value': {'code': 0, 'data': data}}) for data in (
            {'uid': 'id', 'time': 10, 'sign': 'sign', 'qrcode': 'qr-content'},
            {'access_token': 'first', 'refresh_token': 'renew', 'expires_in': 10},
            {'access_token': 'second', 'refresh_token': 'rotated', 'expires_in': 7200},
        )
    ]
    http.get_res.return_value.json.return_value = {'code': 0, 'data': {'status': 2}}
    manager = Mock()
    manager._FileManagerModule__get_storage_oper.return_value = pan
    chain = Mock()
    chain.manage_storage.side_effect = lambda **kw: FileManagerModule.storage_manage(manager, **kw)
    monkeypatch.setattr(manga_u115, 'StorageChain', lambda: chain)
    monkeypatch.setattr(manga_u115, 'StorageHelper', Mock())
    monkeypatch.setattr(manga_u115, '_account', lambda: ('u115', ''))
    monkeypatch.setattr(manga_u115, '_ticket', '')
    monkeypatch.setattr(manga_u115, '_expires', 0.0)
    monkeypatch.setattr(manga_u115, '_listing', Mock())
    monkeypatch.setattr(manga_u115, 'clear_cache', Mock())

    assert not chain.manage_storage(storage='u115', action='generate_auth_url')['success']
    manager._FileManagerModule__get_storage_oper.assert_not_called()
    qr = manga_u115.qr().data
    assert qr == {'ticket': qr['ticket'], 'content': 'qr-content'}
    assert manga_u115.poll({'ticket': 'invalid'}).data['status'] == -1
    http.get_res.assert_not_called()
    assert manga_u115.poll({'ticket': qr['ticket']}).data == {'status': 2, 'tip': ''}
    assert manga_u115.poll({'ticket': qr['ticket']}).data['status'] == -1
    scope = config['reader_scope']
    assert scope and pan.access_token == 'second'
    assert config['reader_scope'] == scope and config['refresh_token'] == 'rotated'
    http.get_res.assert_called_once_with('https://qrcodeapi.115.com/get/status/',
                                         params={'uid': 'id', 'time': 10, 'sign': 'sign'})
    assert [request.args[0] for request in http.post_res.call_args_list] == [
        'https://passportapi.115.com/open/authDeviceCode',
        'https://passportapi.115.com/open/deviceCodeToToken',
        'https://passportapi.115.com/open/refreshToken',
    ]
    assert http.post_res.call_args == call('https://passportapi.115.com/open/refreshToken',
                                           data={'refresh_token': 'renew'})
