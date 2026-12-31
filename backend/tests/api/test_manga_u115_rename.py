"""115 云书架规范命名、预览隔离及写入边界。"""

from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from app.application.manga.u115_rename import rename_plan, suggested_name
from app.schemas.file import FileItem


@pytest.mark.parametrize(('source', 'expected'), [
    ('[作者] 星海_第2卷 [Digital].CBZ', '[作者] 星海 Vol.02.CBZ'),
    ('星海_v1_ch2.5.zip', '星海 Vol.01 Ch.002.5.zip'),
    ('星海第3話.pdf', '星海 Ch.003.pdf'),
    ('(C102) 星海第十二卷【高清】.zip', '(C102) 星海 Vol.12.zip'),
    ('星海 第二十三话.zip', '星海 Ch.023.zip'),
    ('第1-3卷.zip', '第1-3卷.zip'),
    ('01_02.jpg', '01_02.jpg'),
    ('[RAW].rar', '[RAW].rar'),
    ('[作者] 第2卷.txt', '[作者] 第2卷.txt'),
])
def test_suggested_name(source, expected):
    """
    明确标记才转换，保留元信息、原始扩展名和无法识别的内容。
    """
    assert suggested_name(source, False) == expected
    assert suggested_name(expected, False) == expected


def test_conflicts_include_existing_and_duplicate_targets():
    """
    批内冲突及已有目标一律跳过，包括大小写不同的同名目标。
    """
    names = ['A_v1.zip', 'A 第1卷.zip', 'B_v2.zip', 'b Vol.02.ZIP']
    rows = rename_plan([FileItem(fileid=str(i), name=name, type='file') for i, name in enumerate(names)])
    assert len(rows) == 3 and all(row['reason'] for row in rows)


def test_cloud_rename_rechecks_selection_and_reports_partial_failure(monkeypatch):
    """
    不连接真实网盘，验证预览不写入、资源变更失效、越界拒绝和单项失败反馈。
    """
    from app.api.endpoints import manga_u115 as api

    chain = Mock()
    folder = FileItem(fileid='999999999999999999', type='dir', name='Atlas_第1卷')
    book = FileItem(fileid='17', type='file', name='Beta_ch5.rar')
    other = FileItem(fileid='18', type='file', name='Other_ch5.rar')
    chain.list_files_strict.return_value = [folder, book, other]
    monkeypatch.setattr(api, '_account', lambda: ('u115', 'reader'))
    monkeypatch.setattr(api, 'StorageChain', lambda: chain)
    request = api.CloudRenameRequest(cid='12')
    preview = api.rename(request).data
    assert len(preview['rows']) == 3
    chain.rename_file.assert_not_called()
    request.token = preview['token']
    request.ids = ['99']
    with pytest.raises(HTTPException) as invalid:
        api.rename(request)
    assert invalid.value.status_code == 400
    request.ids = [folder.fileid, book.fileid]
    book.name = 'Other.rar'
    with pytest.raises(HTTPException) as stale:
        api.rename(request)
    assert stale.value.status_code == 409
    chain.rename_file.assert_not_called()
    book.name = 'Beta_ch5.rar'
    chain.rename_file.side_effect = [True, OSError()]
    rows = api.rename(request).data['rows']
    assert len(rows) == 2 and not rows[0]['reason'] and rows[1]['reason']
    assert chain.rename_file.call_args_list[0].args == (folder, 'Atlas Vol.01')
    assert chain.rename_file.call_count == 2
    chain.delete_file.assert_not_called()


def test_ai_rename_sanitize_and_preview_apply(monkeypatch):
    """
    验证 AI 建议清洗（保留原扩展名、拦截非法字符与非漫画文件）以及预览缓存、应用和过期保护。
    """
    from app.api.endpoints import manga_u115 as api
    from app.application.manga.u115_rename import rename_plan_ai, sanitize_ai_name

    assert sanitize_ai_name('星海_第1卷.CBZ', '星海 Vol.01', False) == '星海 Vol.01.CBZ'
    assert sanitize_ai_name('星海_第1卷.cbz', '星海/Vol.01', False) == '星海_第1卷.cbz'
    assert sanitize_ai_name('notes.txt', 'notes clean', False) == 'notes.txt'
    assert sanitize_ai_name('星海_raw', '星海', True) == '星海'

    chain = Mock()
    folder = FileItem(fileid='101', type='dir', name='[扫图] 银河铁道_第一卷')
    book = FileItem(fileid='102', type='file', name='[Digital] 银河铁道 第二话.cbz')
    txt = FileItem(fileid='103', type='file', name='说明.txt')
    chain.list_files_strict.return_value = [folder, book, txt]
    monkeypatch.setattr(api, '_account', lambda: ('u115', 'reader'))
    monkeypatch.setattr(api, 'StorageChain', lambda: chain)

    from app.adapters.external import manga_identify

    def fake_suggest(entries, instruction=''):
        assert [e['name'] for e in entries] == [folder.name, book.name]
        return {0: '银河铁道 Vol.01', 1: '银河铁道 Ch.002'}

    monkeypatch.setattr(manga_identify, 'suggest_rename_names', fake_suggest)
    rows = rename_plan_ai([folder, book, txt])
    assert [(r['before'], r['after']) for r in rows] == [
        (book.name, '银河铁道 Ch.002.cbz'),
        (folder.name, '银河铁道 Vol.01'),
    ]

    preview = api.rename(api.CloudRenameRequest(cid='55', engine='ai')).data
    assert preview['engine'] == 'ai'
    assert len(preview['rows']) == 2
    chain.rename_file.assert_not_called()

    chain.rename_file.return_value = True
    applied = api.rename(api.CloudRenameRequest(
        cid='55',
        token=preview['token'],
        ids=['101', '102'],
        engine='ai',
    )).data
    assert applied['engine'] == 'ai'
    assert all(not r['reason'] for r in applied['rows'])
    assert chain.rename_file.call_args_list[0].args == (book, '银河铁道 Ch.002.cbz')
    assert chain.rename_file.call_args_list[1].args == (folder, '银河铁道 Vol.01')

    with pytest.raises(HTTPException) as reused:
        api.rename(api.CloudRenameRequest(cid='55', token=preview['token'], ids=['101'], engine='ai'))
    assert reused.value.status_code == 409
