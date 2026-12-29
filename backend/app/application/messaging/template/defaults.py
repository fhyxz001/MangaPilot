"""
代码管理的通知场景默认文字模板，与用户定制分开维护。
"""

DEFAULT_TEMPLATES: dict[str, dict[str, str]] = {
    "downloadAdded": {
        "title": "{{ title_year }}{% if download_episodes %} {{ season_fmt }} {{ download_episodes }}"
        "{% else %}{{ season_episode }}{% endif %} 开始下载",
        "text": (
            "{% if site_name %}站点：{{ site_name }}{% endif %}"
            "{% if resource_term %}\n质量：{{ resource_term }}{% endif %}"
            "{% if size %}\n大小：{{ size }}{% endif %}"
            "{% if torrent_title %}\n种子：{{ torrent_title }}{% endif %}"
            "{% if pubdate %}\n发布时间：{{ pubdate }}{% endif %}"
            "{% if freedate %}\n免费时间：{{ freedate }}{% endif %}"
            "{% if seeders %}\n做种数：{{ seeders }}{% endif %}"
            "{% if volume_factor %}\n促销：{{ volume_factor }}{% endif %}"
            "{% if hit_and_run %}\nHit&Run：{{ hit_and_run }}{% endif %}"
            "{% if labels %}\n标签：{{ labels }}{% endif %}"
            "{% if description %}\n描述：{{ description }}{% endif %}"
        ),
    },
}
