#
#  Copyright 2024 The InfiniFlow Authors. All Rights Reserved.
#
#  Licensed under the Apache License, Version 2.0 (the "License");
#  you may not use this file except in compliance with the License.
#  You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
#  Unless required by applicable law or agreed to in writing, software
#  distributed under the License is distributed on an "AS IS" BASIS,
#  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#  See the License for the specific language governing permissions and
#  limitations under the License.
#

from quart import request
from api.db import UserTenantRole
from api.db.db_models import UserTenant
from api.db.services.user_service import UserTenantService, UserService, TenantService
from api.db.services.tenant_llm_service import TenantLLMService

from common.constants import RetCode, StatusEnum
from common.misc_utils import get_uuid
from common.time_utils import delta_seconds
from api.utils.api_utils import get_json_result, validate_request, server_error_response, get_data_error_result
from api.utils.web_utils import send_invite_email
from common import settings
from api.apps import smtp_mail_server, login_required, current_user


def check_tenant_permission(tenant_id, user_id, required_roles=None):
    """Check if user has permission to manage a tenant.

    Args:
        tenant_id: The tenant ID to check
        user_id: The user ID to check
        required_roles: List of required roles (default: [OWNER, ADMIN])

    Returns:
        tuple: (has_permission: bool, user_role: str or None)
    """
    if required_roles is None:
        required_roles = [UserTenantRole.OWNER, UserTenantRole.ADMIN]

    user_tenants = UserTenantService.query(user_id=user_id, tenant_id=tenant_id, status=StatusEnum.VALID.value)
    if not user_tenants:
        return False, None

    user_role = user_tenants[0].role
    return user_role in required_roles, user_role


def get_init_tenant_llm(tenant_id):
    """Get initial tenant LLM configuration.

    Args:
        tenant_id: The tenant ID

    Returns:
        list: List of tenant LLM configurations
    """
    from api.apps.user_app import get_init_tenant_llm as user_get_init_tenant_llm
    return user_get_init_tenant_llm(tenant_id)


@manager.route("/create", methods=["POST"])  # noqa: F821
@login_required
@validate_request("name")
async def create_tenant():
    """Create a new standalone tenant (organization).

    Request body:
        name: Tenant name (required)
        description: Tenant description (optional)
    """
    try:
        req = await request.json
        tenant_name = req.get("name", "").strip()

        if not tenant_name:
            return get_data_error_result(message="Tenant name cannot be empty.")

        if len(tenant_name) > 100:
            return get_data_error_result(message="Tenant name is too long (max 100 characters).")

        # Create new tenant
        tenant_id = get_uuid()
        tenant = {
            "id": tenant_id,
            "name": tenant_name,
            "llm_id": settings.CHAT_MDL,
            "embd_id": settings.EMBEDDING_MDL,
            "asr_id": settings.ASR_MDL,
            "parser_ids": settings.PARSERS,
            "img2txt_id": settings.IMAGE2TEXT_MDL,
            "rerank_id": settings.RERANK_MDL,
        }

        # Create user-tenant relationship (creator becomes OWNER)
        usr_tenant = {
            "tenant_id": tenant_id,
            "user_id": current_user.id,
            "invited_by": current_user.id,
            "role": UserTenantRole.OWNER,
        }

        # Initialize tenant LLM configuration
        tenant_llm = get_init_tenant_llm(tenant_id)

        # Save to database
        TenantService.insert(**tenant)
        UserTenantService.insert(**usr_tenant)
        TenantLLMService.insert_many(tenant_llm)

        return get_json_result(data={"tenant_id": tenant_id, "name": tenant_name})
    except Exception as e:
        return server_error_response(e)


@manager.route("/<tenant_id>/info", methods=["GET"])  # noqa: F821
@login_required
def tenant_info(tenant_id):
    """Get tenant information."""
    has_permission, _ = check_tenant_permission(tenant_id, current_user.id, [UserTenantRole.OWNER, UserTenantRole.ADMIN, UserTenantRole.NORMAL])
    if not has_permission:
        return get_json_result(
            data=False,
            message='No authorization to view this tenant.',
            code=RetCode.AUTHENTICATION_ERROR)

    try:
        e, tenant = TenantService.get_by_id(tenant_id)
        if not e:
            return get_data_error_result(message="Tenant not found.")

        tenant_data = tenant.to_dict()
        # Get user's role in this tenant
        user_tenants = UserTenantService.query(user_id=current_user.id, tenant_id=tenant_id, status=StatusEnum.VALID.value)
        if user_tenants:
            tenant_data["user_role"] = user_tenants[0].role

        return get_json_result(data=tenant_data)
    except Exception as e:
        return server_error_response(e)


@manager.route("/<tenant_id>", methods=["PUT"])  # noqa: F821
@login_required
@validate_request("name")
async def update_tenant(tenant_id):
    """Update tenant information (OWNER and ADMIN only)."""
    has_permission, _ = check_tenant_permission(tenant_id, current_user.id)
    if not has_permission:
        return get_json_result(
            data=False,
            message='Only tenant owner or admin can update tenant information.',
            code=RetCode.AUTHENTICATION_ERROR)

    try:
        req = await request.json
        tenant_name = req.get("name", "").strip()

        if not tenant_name:
            return get_data_error_result(message="Tenant name cannot be empty.")

        if len(tenant_name) > 100:
            return get_data_error_result(message="Tenant name is too long (max 100 characters).")

        # Update tenant
        update_data = {"name": tenant_name}
        if not TenantService.update_by_id(tenant_id, update_data):
            return get_data_error_result(message="Failed to update tenant.")

        return get_json_result(data=True)
    except Exception as e:
        return server_error_response(e)


@manager.route("/<tenant_id>/user/list", methods=["GET"])  # noqa: F821
@login_required
def user_list(tenant_id):
    """Get list of users in a tenant (OWNER and ADMIN only)."""
    has_permission, _ = check_tenant_permission(tenant_id, current_user.id)
    if not has_permission:
        return get_json_result(
            data=False,
            message='Only tenant owner or admin can view user list.',
            code=RetCode.AUTHENTICATION_ERROR)

    try:
        users = UserTenantService.get_by_tenant_id(tenant_id)
        for u in users:
            u["delta_seconds"] = delta_seconds(str(u["update_date"]))
        return get_json_result(data=users)
    except Exception as e:
        return server_error_response(e)


@manager.route('/<tenant_id>/user', methods=['POST'])  # noqa: F821
@login_required
@validate_request("email")
async def invite_user(tenant_id):
    """Invite a user to join the tenant (OWNER and ADMIN only)."""
    has_permission, _ = check_tenant_permission(tenant_id, current_user.id)
    if not has_permission:
        return get_json_result(
            data=False,
            message='Only tenant owner or admin can invite users.',
            code=RetCode.AUTHENTICATION_ERROR)

    req = await request.json
    invite_user_email = req["email"]
    invite_users = UserService.query(email=invite_user_email)
    if not invite_users:
        return get_data_error_result(message="User not found.")

    user_id_to_invite = invite_users[0].id
    user_tenants = UserTenantService.query(user_id=user_id_to_invite, tenant_id=tenant_id)
    if user_tenants:
        user_tenant_role = user_tenants[0].role
        if user_tenant_role == UserTenantRole.NORMAL:
            return get_data_error_result(message=f"{invite_user_email} is already in the team.")
        if user_tenant_role == UserTenantRole.ADMIN:
            return get_data_error_result(message=f"{invite_user_email} is already an admin in the team.")
        if user_tenant_role == UserTenantRole.OWNER:
            return get_data_error_result(message=f"{invite_user_email} is the owner of the team.")
        if user_tenant_role == UserTenantRole.INVITE:
            return get_data_error_result(message=f"{invite_user_email} has already been invited.")

    UserTenantService.save(
        id=get_uuid(),
        user_id=user_id_to_invite,
        tenant_id=tenant_id,
        invited_by=current_user.id,
        role=UserTenantRole.INVITE,
        status=StatusEnum.VALID.value)

    if smtp_mail_server and settings.SMTP_CONF:
        from threading import Thread

        user_name = ""
        _, user = UserService.get_by_id(current_user.id)
        if user:
            user_name = user.nickname

        Thread(
            target=send_invite_email,
            args=(invite_user_email, settings.MAIL_FRONTEND_URL, tenant_id, user_name or current_user.email),
            daemon=True
        ).start()

    usr = invite_users[0].to_dict()
    usr = {k: v for k, v in usr.items() if k in ["id", "avatar", "email", "nickname"]}

    return get_json_result(data=usr)


@manager.route('/<tenant_id>/user/<user_id>/role', methods=['PUT'])  # noqa: F821
@login_required
@validate_request("role")
async def update_user_role(tenant_id, user_id):
    """Update user role in tenant (OWNER only can set ADMIN, OWNER and ADMIN can set NORMAL)."""
    has_permission, user_role = check_tenant_permission(tenant_id, current_user.id)
    if not has_permission:
        return get_json_result(
            data=False,
            message='No authorization to manage user roles.',
            code=RetCode.AUTHENTICATION_ERROR)

    req = await request.json
    new_role = req["role"]

    # Validate role
    valid_roles = [UserTenantRole.ADMIN, UserTenantRole.NORMAL]
    if new_role not in valid_roles:
        return get_data_error_result(message=f"Invalid role. Must be one of: {', '.join(valid_roles)}")

    # Only OWNER can set ADMIN role
    if new_role == UserTenantRole.ADMIN and user_role != UserTenantRole.OWNER:
        return get_json_result(
            data=False,
            message='Only tenant owner can assign admin role.',
            code=RetCode.AUTHENTICATION_ERROR)

    # Cannot change own role
    if user_id == current_user.id:
        return get_data_error_result(message="Cannot change your own role.")

    # Check if target user is in the tenant
    target_user_tenants = UserTenantService.query(user_id=user_id, tenant_id=tenant_id, status=StatusEnum.VALID.value)
    if not target_user_tenants:
        return get_data_error_result(message="User is not a member of this tenant.")

    # Cannot change owner's role
    if target_user_tenants[0].role == UserTenantRole.OWNER:
        return get_data_error_result(message="Cannot change the role of the tenant owner.")

    try:
        UserTenantService.filter_update(
            [UserTenant.tenant_id == tenant_id, UserTenant.user_id == user_id],
            {"role": new_role}
        )
        return get_json_result(data=True)
    except Exception as e:
        return server_error_response(e)


@manager.route('/<tenant_id>/user/<user_id>', methods=['DELETE'])  # noqa: F821
@login_required
def remove_user(tenant_id, user_id):
    """Remove a user from tenant (OWNER and ADMIN can remove others, users can remove themselves)."""
    # Users can remove themselves
    if current_user.id == user_id:
        try:
            UserTenantService.filter_delete([UserTenant.tenant_id == tenant_id, UserTenant.user_id == user_id])
            return get_json_result(data=True)
        except Exception as e:
            return server_error_response(e)

    # OWNER and ADMIN can remove other users
    has_permission, user_role = check_tenant_permission(tenant_id, current_user.id)
    if not has_permission:
        return get_json_result(
            data=False,
            message='Only tenant owner or admin can remove users.',
            code=RetCode.AUTHENTICATION_ERROR)

    # Check if target user is in the tenant
    target_user_tenants = UserTenantService.query(user_id=user_id, tenant_id=tenant_id, status=StatusEnum.VALID.value)
    if not target_user_tenants:
        return get_data_error_result(message="User is not a member of this tenant.")

    # Cannot remove owner
    if target_user_tenants[0].role == UserTenantRole.OWNER:
        return get_data_error_result(message="Cannot remove the tenant owner.")

    # Only OWNER can remove ADMIN
    if target_user_tenants[0].role == UserTenantRole.ADMIN and user_role != UserTenantRole.OWNER:
        return get_json_result(
            data=False,
            message='Only tenant owner can remove admins.',
            code=RetCode.AUTHENTICATION_ERROR)

    try:
        UserTenantService.filter_delete([UserTenant.tenant_id == tenant_id, UserTenant.user_id == user_id])
        return get_json_result(data=True)
    except Exception as e:
        return server_error_response(e)


@manager.route("/list", methods=["GET"])  # noqa: F821
@login_required
def tenant_list():
    try:
        users = UserTenantService.get_tenants_by_user_id(current_user.id)
        for u in users:
            u["delta_seconds"] = delta_seconds(str(u["update_date"]))
        return get_json_result(data=users)
    except Exception as e:
        return server_error_response(e)


@manager.route("/agree/<tenant_id>", methods=["PUT"])  # noqa: F821
@login_required
def agree(tenant_id):
    try:
        UserTenantService.filter_update([UserTenant.tenant_id == tenant_id, UserTenant.user_id == current_user.id],
                                        {"role": UserTenantRole.NORMAL})
        return get_json_result(data=True)
    except Exception as e:
        return server_error_response(e)
