# 答辩演示源文件

`mockups/tmall-warehouse/index.html`为OpenDesign工作流的本地演示稿，固定1920×1080画布，支持方向键翻页。`deck.json`保留每页内容与图形配置，`narration.json`保留口播。原生可编辑PowerPoint及PDF在[交付目录](../deliverables/)。

主讲13页分别对应教师目录，附录7页用于追问。正文与录屏合计按6分钟安排，视频由演讲者按[录屏清单](../deliverables/录屏操作清单.md)补入。

查看HTML可以在项目根目录运行：

```powershell
python -m http.server 8289 --bind 127.0.0.1 --directory opendesign
```

然后访问 http://127.0.0.1:8289/ 。端口被占用时换一个空闲端口。该命令仅服务opendesign目录，无需启动完整OpenDesign应用。
