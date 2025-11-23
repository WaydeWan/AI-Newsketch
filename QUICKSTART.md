# 快速启动指南

## ✅ 环境已配置完成

虚拟环境已创建，所有依赖已安装。

## 🚀 下一步操作

### 1. 配置API密钥

创建 `.env` 文件（如果还没有）：
```bash
# 复制示例文件
copy .env.example .env
```

编辑 `.env` 文件，填入你的 Anthropic API 密钥：
```
ANTHROPIC_API_KEY=sk-ant-api03-你的密钥
```

> 💡 获取API密钥：https://console.anthropic.com/

### 2. 启动服务

**在虚拟环境中运行：**
```bash
# 激活虚拟环境（如果还没激活）
.\venv\Scripts\Activate.ps1

# 启动服务
python main.py
```

**或者直接运行（如果虚拟环境已激活）：**
```bash
python main.py
```

### 3. 访问应用

打开浏览器访问：**http://localhost:8000**

## 📝 使用说明

1. 选择简报类型（早报/晚报）
2. 选择领域（或选择"所有领域"）
3. 点击"生成总结"按钮
4. 等待30-60秒（取决于网络和API响应）
5. 查看生成的总结

## 🧪 测试环境（可选）

运行测试脚本检查配置：
```bash
python test_setup.py
```

## ⚠️ 注意事项

- 首次运行需要配置 `.env` 文件
- 确保网络可以访问RSS源和Anthropic API
- 生成总结需要30-60秒，请耐心等待

## 🐛 常见问题

**问题：找不到模块**
- 确保虚拟环境已激活
- 重新安装依赖：`pip install -r requirements.txt`

**问题：API调用失败**
- 检查 `.env` 文件中的API密钥是否正确
- 确认API密钥有效且有额度

**问题：RSS采集失败**
- 检查网络连接
- 某些RSS源可能需要代理

