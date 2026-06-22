<!-- tags: API,开发者,接口文档,V2 -->
# API 接口文档 V2

本文档描述了系统提供的 REST API 接口，所有接口均支持 JSON 和表单格式。

## 一、认证接口

### 1.1 用户登录

POST /api/v2/auth/login

请求参数：
- username：用户名（或邮箱）
- password：密码
- remember：是否记住登录（可选）

返回值：
- access_token：访问令牌
- refresh_token：刷新令牌
- expires_in：过期时间（秒）
- user：用户基本信息

### 1.2 刷新令牌

POST /api/v2/auth/refresh

### 1.3 登出系统

POST /api/v2/auth/logout

### 1.4 获取当前用户信息

GET /api/v2/auth/me

## 二、版本接口

### 2.1 创建版本

POST /api/v2/versions

### 2.2 获取版本列表

GET /api/v2/versions

### 2.3 对比两个版本

GET /api/v2/versions/diff?old=VID1&new=VID2

### 2.4 导出差异报告

GET /api/v2/versions/{id}/export

## 三、文档接口

### 3.1 获取文档列表

GET /api/v2/documents

### 3.2 上传新文档

POST /api/v2/documents/upload

### 3.3 获取文档详情

GET /api/v2/documents/{id}

### 3.4 更新文档内容

PUT /api/v2/documents/{id}

### 3.5 删除文档

DELETE /api/v2/documents/{id}

## 四、搜索接口

### 4.1 全文搜索

GET /api/v2/search?q=关键词&scope=all
