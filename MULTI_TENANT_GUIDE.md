# RAGFlow 多租户系统使用指南

## 概述

RAGFlow 现在支持完整的多租户多用户机制，允许：
- 创建独立的组织租户（不仅仅是个人租户）
- 每个租户有独立的管理员（Admin）
- 每个租户下有多个用户，支持不同角色
- 用户可以配置知识库是否对同租户下其他用户可见
- 完整的租户隔离，确保不同租户的数据相互隔离

## 架构说明

### 数据模型

1. **User（用户表）**：存储用户基本信息
2. **Tenant（租户表）**：存储租户信息（组织或个人租户）
3. **UserTenant（用户-租户关联表）**：管理用户与租户的关系及角色
4. **Knowledgebase（知识库表）**：
   - `tenant_id`: 所属租户 ID（实现租户隔离）
   - `created_by`: 创建者用户 ID
   - `permission`: 可见性（"me" = 仅创建者，"team" = 团队共享）

### 用户角色

- **OWNER（所有者）**：租户创建者，拥有最高权限
- **ADMIN（管理员）**：可以管理租户成员、邀请用户、设置普通成员角色
- **NORMAL（普通成员）**：可以创建和管理自己的知识库，查看团队共享的知识库
- **INVITE（待加入）**：已被邀请但尚未接受邀请的用户

## API 端点

### 租户管理

#### 1. 创建独立租户
```http
POST /api/v1/tenant/create
Authorization: Bearer <token>
Content-Type: application/json

{
  "name": "我的组织"
}
```

**响应：**
```json
{
  "code": 0,
  "data": {
    "tenant_id": "xxx",
    "name": "我的组织"
  }
}
```

#### 2. 获取租户信息
```http
GET /api/v1/tenant/<tenant_id>/info
Authorization: Bearer <token>
```

#### 3. 更新租户信息
```http
PUT /api/v1/tenant/<tenant_id>
Authorization: Bearer <token>
Content-Type: application/json

{
  "name": "新的租户名称"
}
```

**权限要求：** OWNER 或 ADMIN

#### 4. 获取用户所属租户列表
```http
GET /api/v1/tenant/list
Authorization: Bearer <token>
```

### 租户成员管理

#### 1. 获取租户成员列表
```http
GET /api/v1/tenant/<tenant_id>/user/list
Authorization: Bearer <token>
```

**权限要求：** OWNER 或 ADMIN

#### 2. 邀请用户加入租户
```http
POST /api/v1/tenant/<tenant_id>/user
Authorization: Bearer <token>
Content-Type: application/json

{
  "email": "user@example.com"
}
```

**权限要求：** OWNER 或 ADMIN

**说明：** 用户将收到邀请状态，需要同意后才能正式加入

#### 3. 同意加入租户
```http
PUT /api/v1/tenant/agree/<tenant_id>
Authorization: Bearer <token>
```

#### 4. 更新用户角色
```http
PUT /api/v1/tenant/<tenant_id>/user/<user_id>/role
Authorization: Bearer <token>
Content-Type: application/json

{
  "role": "admin"  // 或 "normal"
}
```

**权限要求：**
- 设置 ADMIN 角色：仅 OWNER
- 设置 NORMAL 角色：OWNER 或 ADMIN

#### 5. 移除租户成员
```http
DELETE /api/v1/tenant/<tenant_id>/user/<user_id>
Authorization: Bearer <token>
```

**权限要求：**
- 移除 ADMIN：仅 OWNER
- 移除 NORMAL：OWNER 或 ADMIN
- 用户可以移除自己（退出租户）

### 知识库管理

#### 1. 获取可用租户列表（创建知识库时使用）
```http
GET /api/v1/kb/available_tenants
Authorization: Bearer <token>
```

**响应：**
```json
{
  "code": 0,
  "data": [
    {
      "tenant_id": "user_id",
      "tenant_name": "Personal",
      "is_personal": true,
      "role": "owner"
    },
    {
      "tenant_id": "org_id",
      "tenant_name": "我的组织",
      "is_personal": false,
      "role": "admin"
    }
  ]
}
```

#### 2. 创建知识库（支持选择租户）
```http
POST /api/v1/kb/create
Authorization: Bearer <token>
Content-Type: application/json

{
  "name": "我的知识库",
  "tenant_id": "org_id",  // 可选，默认为用户个人租户
  "permission": "team",   // "me" 或 "team"，默认 "me"
  "description": "描述"
}
```

**说明：**
- `tenant_id` 可选，不指定则创建在个人租户下
- `permission`:
  - `"me"`: 仅创建者可见
  - `"team"`: 同租户下所有成员可见

#### 3. 获取知识库列表（支持租户过滤）
```http
POST /api/v1/kb/list?page=1&page_size=10
Authorization: Bearer <token>
Content-Type: application/json

{
  "tenant_id": "org_id"  // 可选，过滤特定租户的知识库
}
```

**响应中会包含 `tenant_name` 字段**

## 使用场景

### 场景 1：个人使用
用户注册后自动拥有个人租户，所有知识库默认创建在个人租户下。

### 场景 2：团队协作
1. **创建组织租户**
   ```bash
   # 用户 A 创建组织
   POST /api/v1/tenant/create
   { "name": "AI 研发团队" }
   ```

2. **邀请团队成员**
   ```bash
   # 用户 A（OWNER）邀请用户 B
   POST /api/v1/tenant/{tenant_id}/user
   { "email": "userB@example.com" }

   # 用户 B 接受邀请
   PUT /api/v1/tenant/agree/{tenant_id}
   ```

3. **设置管理员**
   ```bash
   # 用户 A 设置用户 B 为管理员
   PUT /api/v1/tenant/{tenant_id}/user/{userB_id}/role
   { "role": "admin" }
   ```

4. **创建团队知识库**
   ```bash
   # 用户 B 在组织租户下创建团队共享知识库
   POST /api/v1/kb/create
   {
     "name": "团队文档库",
     "tenant_id": "{tenant_id}",
     "permission": "team"
   }
   ```

### 场景 3：混合使用
用户可以同时：
- 在个人租户下创建私人知识库
- 加入多个组织租户
- 在不同组织租户下创建知识库
- 控制每个知识库的可见性（私有或团队共享）

## 权限矩阵

| 操作 | OWNER | ADMIN | NORMAL | INVITE |
|------|-------|-------|--------|--------|
| 查看租户信息 | ✅ | ✅ | ✅ | ❌ |
| 更新租户信息 | ✅ | ✅ | ❌ | ❌ |
| 查看成员列表 | ✅ | ✅ | ❌ | ❌ |
| 邀请新成员 | ✅ | ✅ | ❌ | ❌ |
| 设置 ADMIN 角色 | ✅ | ❌ | ❌ | ❌ |
| 设置 NORMAL 角色 | ✅ | ✅ | ❌ | ❌ |
| 移除 ADMIN | ✅ | ❌ | ❌ | ❌ |
| 移除 NORMAL | ✅ | ✅ | ❌ | ❌ |
| 创建知识库 | ✅ | ✅ | ✅ | ❌ |
| 查看团队知识库 | ✅ | ✅ | ✅ | ❌ |
| 退出租户 | ❌ | ✅ | ✅ | ✅ |

**注意：** OWNER 不能被移除，也不能自己退出租户

## 数据隔离保证

1. **租户级隔离**：
   - 不同租户的知识库通过 `tenant_id` 完全隔离
   - 用户只能访问其所属租户的知识库

2. **知识库级权限**：
   - `permission = "me"`: 仅创建者可见
   - `permission = "team"`: 同租户所有成员可见（INVITE 状态除外）

3. **查询过滤**：
   - 所有知识库查询都会自动过滤用户有权限访问的租户
   - API 会验证用户对租户的访问权限

## 迁移说明

### 现有用户
- 所有现有用户已经拥有个人租户（`tenant_id = user_id`）
- 现有知识库继续在个人租户下工作，无需迁移
- 现有行为完全兼容，不会破坏现有功能

### 新功能启用
新功能是可选的，用户可以：
1. 继续使用个人租户（默认行为）
2. 创建新的组织租户进行团队协作
3. 加入他人创建的组织租户

## 最佳实践

1. **命名规范**：为租户使用清晰的名称（如 "XX 公司研发部"）
2. **角色分配**：
   - 给予信任的成员 ADMIN 角色
   - 普通协作者使用 NORMAL 角色
3. **知识库可见性**：
   - 团队共享资料使用 `permission = "team"`
   - 个人草稿使用 `permission = "me"`
4. **定期审查**：定期检查租户成员，移除不再需要的成员

## 故障排查

### 无法创建知识库
- 检查是否已接受租户邀请（状态不能是 INVITE）
- 确认 `tenant_id` 有效且用户是该租户成员

### 看不到团队知识库
- 检查知识库 `permission` 是否为 "team"
- 确认用户已正式加入租户（不是 INVITE 状态）

### 无法邀请用户
- 确认你的角色是 OWNER 或 ADMIN
- 确认被邀请用户已注册

### 无法设置管理员
- 只有 OWNER 可以设置 ADMIN 角色
- 不能修改自己的角色
- 不能修改 OWNER 的角色
