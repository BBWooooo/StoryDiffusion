# 故事画室

页面按 Figma 的桌面工作台和蓝黄液态玻璃组件规范实现。示例区域使用项目已有的黄衣角色图临时填充。页面中的参考图上传、随机种子、数值滑块、生成、结果排版和导出都可操作。

## VS2022 预览

解压后用 VS2022 的「文件 → 打开 → 文件夹」打开本目录。浏览器可以直接打开 `web/index.html` 查看页面样式。生成和完整的导出功能通过本地网页服务使用。

在 VS2022 终端进入本目录。网页服务依赖缺失时，先在网页服务的 Python 环境执行 `python -m pip install fastapi uvicorn python-multipart Pillow gradio_client`。随后运行以下命令。

```powershell
python studio_server.py
```

浏览器打开 `http://127.0.0.1:8000`。点击「导出 PDF」后，可在导出弹窗中选择 PDF 或 PNG 长图。PDF 通过浏览器的打印面板选择「另存为 PDF」。

## 接入原有模型

在另一个终端激活原先能运行 StoryDiffusion 低显存版的 Python 环境，再执行：

```powershell
python launch_backend.py --repo "D:\StoryDiffusion"
```

该终端需保持运行。启动器使用原仓库的模型与依赖，将 Gradio 绑定到 `127.0.0.1:7860`。如果原应用已在该地址运行，可以直接使用。若模型端口不同，两条命令分别使用相同的 `--port` 和 `--backend-port` 参数。网页调用原应用的 `/process_generation` 接口。原仓库目录需要允许模型加载和生成结果写入，同时模型的 Python、CUDA 和权重需要就绪。

角色按「[角色名] 外观描述」输入。每行故事是一幅分镜，可以在行尾用 `#` 附加单独的导出文案。参考图模式按角色顺序上传，每个角色一张。PhotoMaker 的角色描述需包含 `img`，例如「[小雨] girl img，黑色短发」。页面将中文故事原样传给现有模型，模型对中文提示词的表现取决于所用权重。

