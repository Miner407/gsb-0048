<!-- tags: API,开发者,接口文档 -->
# API 接口文档 V1

本文档描述了系统提供的 REST API 接口。

## 一、认证接口

### 1.1 登录

POST /api/auth/login

请求参数：
- username：用户名
- password：密码

返回值：
- token：访问令牌
- expires_in：过期时间（秒）

### 1.2 登出

POST /api/auth/logout

### 1.3 刷新令牌

POST /api/auth/refresh

## 二、文档接口

### 2.1 获取文档列表

GET /api/documents

### 2.2 上传文档

POST /api/documents/upload

### 2.3 删除文档

DELETE /api/documents/{id}

## 三、版本接口

### 3.1 创建版本

POST /api/versions

### 3.2 获取版本列表

GET /api/versions

### 3.3 对比版本

GET /api/versions/diff

## 四、搜索接口

### 4.1 全文搜索

GET /api/search?q=关键词
