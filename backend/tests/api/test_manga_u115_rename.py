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
