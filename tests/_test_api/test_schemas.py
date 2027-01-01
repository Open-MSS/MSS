# -*- coding: utf-8 -*-
"""

    tests._test_api.test_schemas
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    Round-trip tests for mslib.mscolab.api.schemas: for each dataclass,
    serialize -> parse -> compare. These only check each schema against
    itself; tests/_test_mscolab/test_api_contract.py checks the schemas
    against the real Flask routes.

    This file is part of MSS.

    :copyright: Copyright 2026 Reimar Bauer
    :copyright: Copyright 2026-2027 by the MSS team, see AUTHORS.
    :license: APACHE-2.0, see LICENSE for details.

    Licensed under the Apache License, Version 2.0 (the "License");
    you may not use this file except in compliance with the License.
    You may obtain a copy of the License at

       http://www.apache.org/licenses/LICENSE-2.0

    Unless required by applicable law or agreed to in writing, software
    distributed under the License is distributed on an "AS IS" BASIS,
    WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
    See the License for the specific language governing permissions and
    limitations under the License.
"""

import json

import pytest

from mslib.mscolab.api.schemas import (
    AUTH_FAILED_TEXT,
    AuthorizedUserInfo,
    BulkPermissionsRequest,
    BulkPermissionsResponse,
    ChangeInfo,
    ChatMessageInfo,
    CreateOperationRequest,
    CreateOperationResponse,
    DeleteBulkPermissionsRequest,
    DeleteBulkPermissionsResponse,
    DeleteOperationRequest,
    DeleteOperationResponse,
    DeleteOwnAccountResponse,
    LogoutEverywhereResponse,
    FetchProfileImageRequest,
    GetActiveUsersRequest,
    GetActiveUsersResponse,
    GetAllChangesRequest,
    GetAllChangesResponse,
    GetAuthorizedUsersRequest,
    GetAuthorizedUsersResponse,
    GetChangeContentRequest,
    GetChangeContentResponse,
    GetCreatorOfOperationRequest,
    GetCreatorOfOperationResponse,
    GetMessagesRequest,
    GetMessagesResponse,
    GetOperationByIdRequest,
    GetOperationByIdResponse,
    GetOperationsRequest,
    GetOperationsResponse,
    GetOperationUsersRequest,
    GetOperationUsersResponse,
    GetUserResponse,
    IdpLinkRequest,
    IdpLinkResponse,
    IdpLoginAuthRequest,
    IdpLoginAuthResponse,
    IdpUserInfo,
    ImportPermissionsRequest,
    ImportPermissionsResponse,
    InvalidRequest,
    LoginRequest,
    LoginResponse,
    MessageAttachmentRequest,
    MessageAttachmentResponse,
    OperationInfo,
    ProfileImageMessageResponse,
    RegisterRequest,
    RegisterResponse,
    SetVersionNameRequest,
    SetVersionNameResponse,
    StatusResponse,
    UndoChangesRequest,
    UndoChangesResponse,
    UpdateOperationRequest,
    UpdateOperationResponse,
    UserInfo,
    int_field,
)


class Test_CreateOperationRequest:
    def test_round_trip_all_fields(self):
        req = CreateOperationRequest(
            path="my_operation", description="a description", category="mycat", content="<xml/>", active=False)
        assert CreateOperationRequest.from_form(req.to_form_data()) == req

    def test_round_trip_defaults(self):
        req = CreateOperationRequest(path="my_operation")
        assert CreateOperationRequest.from_form(req.to_form_data()) == req

    def test_to_form_data_omits_unset_optional_fields(self):
        req = CreateOperationRequest(path="my_operation")
        data = req.to_form_data()
        assert "description" not in data
        assert "content" not in data

    def test_from_form_matches_the_bare_request_form_reads_it_replaces(self):
        # Mirrors mslib.mscolab.blueprints.operation.create_operation's previous
        # manual request.form reads -- a plain dict stands in for Flask's
        # request.form here since from_form only uses __getitem__/get.
        form = {"path": "my_operation"}
        assert CreateOperationRequest.from_form(form) == CreateOperationRequest(path="my_operation")

    def test_from_form_requires_path(self):
        with pytest.raises(KeyError):
            CreateOperationRequest.from_form({})

    def test_active_string_encoding_round_trips(self):
        for active in (True, False):
            req = CreateOperationRequest(path="p", active=active)
            assert CreateOperationRequest.from_form(req.to_form_data()).active is active


class Test_CreateOperationResponse:
    @pytest.mark.parametrize("success", [True, False])
    def test_round_trip(self, success):
        response = CreateOperationResponse(success=success)
        assert CreateOperationResponse.from_text(response.to_text()) == response

    def test_wire_format_is_unchanged(self):
        # The route used to return str(bool) directly; from_text/to_text must
        # keep producing/accepting exactly that, since older clients (and the
        # test helpers in tests/utils.py) still compare against "True"/"False".
        assert CreateOperationResponse(success=True).to_text() == "True"
        assert CreateOperationResponse(success=False).to_text() == "False"


class Test_OperationInfo:
    def test_round_trip(self):
        op = OperationInfo(
            op_id=1, access_level="creator", path="p", description="d", category="default", active=True)
        assert OperationInfo.from_dict(op.to_dict()) == op

    def test_from_dict_requires_active(self):
        # every supported server (8.3.3 and later) sends it
        data = {"op_id": 1, "access_level": "creator", "path": "p", "description": None, "category": "default"}
        with pytest.raises(KeyError):
            OperationInfo.from_dict(data)


class Test_GetOperationsRequest:
    def test_round_trip(self):
        req = GetOperationsRequest(skip_archived=True)
        assert GetOperationsRequest.from_args_and_form(req.to_params(), {}) == req

    def test_default(self):
        req = GetOperationsRequest()
        assert req.skip_archived is False
        assert GetOperationsRequest.from_args_and_form({}, {}) == req

    def test_args_take_precedence_over_form(self):
        # Mirrors the route's request.args.get(x, request.form.get(x, default)).
        parsed = GetOperationsRequest.from_args_and_form({"skip_archived": "True"}, {"skip_archived": "False"})
        assert parsed.skip_archived is True

    def test_form_of_older_clients(self):
        # msui up to 11.x sent the parameters of GET requests in the body
        assert GetOperationsRequest.from_args_and_form({}, {"skip_archived": "True"}).skip_archived is True


class Test_GetOperationsResponse:
    def test_round_trip(self):
        response = GetOperationsResponse(operations=[
            OperationInfo(op_id=1, access_level="creator", path="a", description=None, category="default",
                          active=True),
            OperationInfo(op_id=2, access_level="collaborator", path="b", description="d", category="cat",
                          active=False),
        ])
        assert GetOperationsResponse.from_text(response.to_text()) == response

    def test_round_trip_empty(self):
        response = GetOperationsResponse(operations=[])
        assert GetOperationsResponse.from_text(response.to_text()) == response

    def test_manager_dicts_serialize_like_typed_entries(self):
        op = OperationInfo(op_id=1, access_level="creator", path="a", description=None, category="default",
                           active=True)
        typed = GetOperationsResponse(operations=[op])
        assert GetOperationsResponse(operations=[op.to_dict()]).to_text() == typed.to_text()

    def test_auth_failure_sentinel(self):
        assert GetOperationsResponse.from_text(AUTH_FAILED_TEXT) is None


class Test_GetOperationByIdRequest:
    def test_round_trip(self):
        req = GetOperationByIdRequest(op_id=42)
        assert GetOperationByIdRequest.from_args_and_form(req.to_params(), {}) == req

    @pytest.mark.parametrize("args", [{}, {"op_id": "abc"}, {"op_id": "1.0"}, {"op_id": ""}])
    def test_missing_or_non_integer_op_id_is_invalid(self, args):
        with pytest.raises(InvalidRequest, match="op_id must be an integer"):
            GetOperationByIdRequest.from_args_and_form(args, {})


class Test_GetOperationByIdResponse:
    def test_round_trip(self):
        response = GetOperationByIdResponse(content="<xml/>")
        assert GetOperationByIdResponse.from_text(response.to_text()) == response

    def test_auth_failure_sentinel(self):
        # Also covers fm.get_file() returning False (operation not found /
        # not a member) -- indistinguishable from an auth failure on the wire.
        assert GetOperationByIdResponse.from_text(AUTH_FAILED_TEXT) is None


class Test_DeleteOperationRequest:
    def test_round_trip(self):
        req = DeleteOperationRequest(op_id=42)
        assert DeleteOperationRequest.from_form(req.to_form_data()) == req

    def test_missing_op_id_defaults_to_zero(self):
        assert DeleteOperationRequest.from_form({}) == DeleteOperationRequest(op_id=0)


class Test_DeleteOperationResponse:
    @pytest.mark.parametrize("success", [True, False])
    def test_round_trip(self, success):
        response = DeleteOperationResponse(success=success, message="m")
        assert DeleteOperationResponse.from_text(response.to_text()) == response

    def test_to_dict_matches_to_text(self):
        # to_dict() feeds flask.jsonify() in the blueprint handler (keeps the
        # route's original application/json Content-Type); to_text() is what
        # the client parses. Both must describe the same wire shape.
        response = DeleteOperationResponse(success=True, message="m")
        assert response.to_dict() == json.loads(response.to_text())

    def test_auth_failure_sentinel(self):
        assert DeleteOperationResponse.from_text(AUTH_FAILED_TEXT) is None


class Test_UpdateOperationRequest:
    def test_round_trip(self):
        req = UpdateOperationRequest(op_id=1, attribute="category", value="mycat")
        assert UpdateOperationRequest.from_form(req.to_form_data()) == req

    def test_from_form_requires_attribute_and_value(self):
        with pytest.raises(KeyError):
            UpdateOperationRequest.from_form({"op_id": 1})
        with pytest.raises(KeyError):
            UpdateOperationRequest.from_form({"op_id": 1, "attribute": "category"})

    def test_from_form_requires_op_id(self):
        with pytest.raises(InvalidRequest):
            UpdateOperationRequest.from_form({"attribute": "category", "value": "mycat"})


class Test_UpdateOperationResponse:
    @pytest.mark.parametrize("success", [True, False])
    def test_round_trip(self, success):
        response = UpdateOperationResponse(success=success)
        assert UpdateOperationResponse.from_text(response.to_text()) == response

    def test_wire_format_is_unchanged(self):
        assert UpdateOperationResponse(success=True).to_text() == "True"
        assert UpdateOperationResponse(success=False).to_text() == "False"


class Test_GetCreatorOfOperationRequest:
    def test_round_trip(self):
        req = GetCreatorOfOperationRequest(op_id=1)
        assert GetCreatorOfOperationRequest.from_args_and_form(req.to_params(), {}) == req

    def test_op_id_is_converted_to_int(self):
        assert GetCreatorOfOperationRequest.from_args_and_form({"op_id": "1"}, {}).op_id == 1

    def test_non_integer_op_id_is_invalid(self):
        # SQLite would match "1.0" to operation 1
        with pytest.raises(InvalidRequest):
            GetCreatorOfOperationRequest.from_args_and_form({"op_id": "1.0"}, {})


class Test_GetCreatorOfOperationResponse:
    def test_round_trip_success(self):
        response = GetCreatorOfOperationResponse(success=True, username="berta")
        assert GetCreatorOfOperationResponse.from_text(json.dumps(response.to_dict())) == response

    def test_round_trip_failure(self):
        response = GetCreatorOfOperationResponse(success=False, message="You don't have access to this data")
        assert GetCreatorOfOperationResponse.from_text(json.dumps(response.to_dict())) == response

    def test_auth_failed_returns_none(self):
        assert GetCreatorOfOperationResponse.from_text(AUTH_FAILED_TEXT) is None

    def test_to_dict_only_includes_the_relevant_field(self):
        assert "message" not in GetCreatorOfOperationResponse(success=True, username="berta").to_dict()
        assert "username" not in GetCreatorOfOperationResponse(success=False, message="m").to_dict()


class Test_DeleteBulkPermissionsRequest:
    def test_round_trip(self):
        req = DeleteBulkPermissionsRequest(op_id=1, user_ids=[2, 3])
        assert DeleteBulkPermissionsRequest.from_form(req.to_form_data()) == req

    def test_round_trip_empty_user_ids(self):
        req = DeleteBulkPermissionsRequest(op_id=1, user_ids=[])
        assert DeleteBulkPermissionsRequest.from_form(req.to_form_data()) == req

    def test_missing_selected_userids_defaults_to_empty(self):
        assert DeleteBulkPermissionsRequest.from_form({"op_id": 1}) == DeleteBulkPermissionsRequest(
            op_id=1, user_ids=[])

    @pytest.mark.parametrize("selected_userids", ["abc", "5", '{"a": 1}', '["a"]', "[1.5]"])
    def test_selected_userids_must_be_a_list_of_integers(self, selected_userids):
        with pytest.raises(InvalidRequest, match="selected_userids must be"):
            DeleteBulkPermissionsRequest.from_form({"op_id": 1, "selected_userids": selected_userids})


class Test_DeleteBulkPermissionsResponse:
    @pytest.mark.parametrize("success", [True, False])
    def test_round_trip(self, success):
        response = DeleteBulkPermissionsResponse(success=success, message="m")
        assert DeleteBulkPermissionsResponse.from_text(response.to_text()) == response

    def test_auth_failure_sentinel(self):
        assert DeleteBulkPermissionsResponse.from_text(AUTH_FAILED_TEXT) is None


class Test_UserInfo:
    def test_round_trip(self):
        user = UserInfo(id=1, username="berta", fullname="Berta Test")
        assert UserInfo.from_dict(user.to_dict()) == user

    @pytest.mark.parametrize("data", [
        {"id": 1, "username": "berta"},
        {"id": 1, "username": "berta", "fullname": None},
    ])
    def test_from_dict_without_fullname(self, data):
        # servers before 11.0.0 send no fullname; the column is nullable (#3282)
        assert UserInfo.from_dict(data) == UserInfo(id=1, username="berta", fullname="")

    def test_null_fullname_is_sent_as_empty_string(self):
        # the server builds UserInfo from a nullable column
        assert UserInfo(id=1, username="berta", fullname=None).to_dict()["fullname"] == ""


class Test_GetUserResponse:
    def test_round_trip(self):
        response = GetUserResponse(user=UserInfo(id=1, username="berta", fullname="Berta Test"))
        assert GetUserResponse.from_text(response.to_text()) == response

    def test_auth_failure_sentinel(self):
        assert GetUserResponse.from_text(AUTH_FAILED_TEXT) is None


class Test_LoginRequest:
    def test_round_trip(self):
        req = LoginRequest(email="berta@example.com", password="secret")
        assert LoginRequest.from_form(req.to_form_data()) == req

    def test_from_form_requires_email_and_password(self):
        with pytest.raises(KeyError):
            LoginRequest.from_form({"email": "berta@example.com"})


class Test_LoginResponse:
    def test_round_trip(self):
        response = LoginResponse(token="abc", user=UserInfo(id=1, username="berta", fullname="Berta Test"))
        assert LoginResponse.from_text(response.to_text()) == response

    def test_auth_failure_sentinel(self):
        assert LoginResponse.from_text(AUTH_FAILED_TEXT) is None

    def test_from_text_of_server_before_11(self):
        response = LoginResponse.from_text('{"token": "abc", "user": {"username": "berta", "id": 1}}')
        assert response == LoginResponse(token="abc", user=UserInfo(id=1, username="berta", fullname=""))


class Test_FetchProfileImageRequest:
    def test_round_trip(self):
        req = FetchProfileImageRequest(user_id=1, op_id=2)
        assert FetchProfileImageRequest.from_args_and_form(req.to_params(), {}) == req

    def test_op_id_defaults_to_none_and_is_omitted(self):
        req = FetchProfileImageRequest(user_id=1)
        data = req.to_params()
        assert "op_id" not in data
        assert FetchProfileImageRequest.from_args_and_form(data, {}) == req

    def test_user_id_in_the_body_of_older_clients(self):
        # msui up to 11.x sent it in the body
        req = FetchProfileImageRequest(user_id=1, op_id=2)
        assert FetchProfileImageRequest.from_args_and_form({}, {"user_id": 1, "op_id": 2}) == req


class Test_ProfileImageMessageResponse:
    def test_round_trip(self):
        response = ProfileImageMessageResponse(message="File too large")
        assert ProfileImageMessageResponse.from_text(json.dumps(response.to_dict())) == response


class Test_DeleteOwnAccountResponse:
    @pytest.mark.parametrize("success", [True, False])
    def test_round_trip(self, success):
        response = DeleteOwnAccountResponse(success=success)
        assert DeleteOwnAccountResponse.from_text(json.dumps(response.to_dict())) == response

    def test_auth_failure_sentinel(self):
        assert DeleteOwnAccountResponse.from_text(AUTH_FAILED_TEXT) is None


class Test_LogoutEverywhereResponse:
    def test_round_trip(self):
        response = LogoutEverywhereResponse(success=True)
        assert LogoutEverywhereResponse.from_text(json.dumps(response.to_dict())) == response

    def test_auth_failure_sentinel(self):
        assert LogoutEverywhereResponse.from_text(AUTH_FAILED_TEXT) is None


class Test_GetOperationUsersRequest:
    def test_round_trip(self):
        req = GetOperationUsersRequest(op_id=1)
        assert GetOperationUsersRequest.from_args_and_form(req.to_params(), {}) == req


class Test_GetOperationUsersResponse:
    def test_round_trip_success(self):
        response = GetOperationUsersResponse(success=True, users=[["berta", 1], ["carla", 2]])
        assert GetOperationUsersResponse.from_text(json.dumps(response.to_dict())) == response

    def test_round_trip_failure(self):
        response = GetOperationUsersResponse(success=False, message="You don't have access to this data")
        assert GetOperationUsersResponse.from_text(json.dumps(response.to_dict())) == response

    def test_auth_failure_sentinel(self):
        assert GetOperationUsersResponse.from_text(AUTH_FAILED_TEXT) is None


class Test_BulkPermissionsRequest:
    def test_round_trip(self):
        req = BulkPermissionsRequest(op_id=1, user_ids=[2, 3], access_level="collaborator")
        assert BulkPermissionsRequest.from_form(req.to_form_data()) == req


class Test_BulkPermissionsResponse:
    @pytest.mark.parametrize("success", [True, False])
    def test_round_trip(self, success):
        response = BulkPermissionsResponse(success=success, message="m")
        assert BulkPermissionsResponse.from_text(json.dumps(response.to_dict())) == response

    def test_auth_failure_sentinel(self):
        assert BulkPermissionsResponse.from_text(AUTH_FAILED_TEXT) is None


class Test_ImportPermissionsRequest:
    def test_round_trip(self):
        req = ImportPermissionsRequest(current_op_id=1, import_op_id=2)
        assert ImportPermissionsRequest.from_form(req.to_form_data()) == req


class Test_ImportPermissionsResponse:
    def test_round_trip_success_has_no_message(self):
        response = ImportPermissionsResponse(success=True)
        assert response.to_dict() == {"success": True}
        assert ImportPermissionsResponse.from_text(json.dumps(response.to_dict())) == response

    def test_round_trip_failure(self):
        response = ImportPermissionsResponse(success=False, message="Some error occurred")
        assert ImportPermissionsResponse.from_text(json.dumps(response.to_dict())) == response

    def test_auth_failure_sentinel(self):
        assert ImportPermissionsResponse.from_text(AUTH_FAILED_TEXT) is None


class Test_AuthorizedUserInfo:
    def test_round_trip(self):
        user = AuthorizedUserInfo(username="berta", access_level="creator", id=1)
        assert AuthorizedUserInfo.from_dict(user.to_dict()) == user


class Test_GetAuthorizedUsersRequest:
    def test_round_trip(self):
        req = GetAuthorizedUsersRequest(op_id=1)
        assert GetAuthorizedUsersRequest.from_args_and_form(req.to_params(), {}) == req


class Test_GetAuthorizedUsersResponse:
    def test_round_trip(self):
        response = GetAuthorizedUsersResponse(users=[
            AuthorizedUserInfo(username="berta", access_level="creator", id=1),
            AuthorizedUserInfo(username="carla", access_level="collaborator", id=2),
        ])
        assert GetAuthorizedUsersResponse.from_text(response.to_text()) == response

    def test_round_trip_empty(self):
        response = GetAuthorizedUsersResponse(users=[])
        assert GetAuthorizedUsersResponse.from_text(response.to_text()) == response

    def test_auth_failure_sentinel(self):
        assert GetAuthorizedUsersResponse.from_text(AUTH_FAILED_TEXT) is None


class Test_GetActiveUsersRequest:
    def test_round_trip(self):
        req = GetActiveUsersRequest(op_id=1)
        assert GetActiveUsersRequest.from_args_and_form(req.to_params(), {}) == req


class Test_GetActiveUsersResponse:
    def test_round_trip(self):
        response = GetActiveUsersResponse(active_users=[1, 2, 3])
        assert GetActiveUsersResponse.from_text(json.dumps(response.to_dict())) == response

    def test_round_trip_empty(self):
        response = GetActiveUsersResponse(active_users=[])
        assert GetActiveUsersResponse.from_text(json.dumps(response.to_dict())) == response

    def test_auth_failure_sentinel(self):
        assert GetActiveUsersResponse.from_text(AUTH_FAILED_TEXT) is None


class Test_ChangeInfo:
    def test_round_trip(self):
        change = ChangeInfo(id=1, comment="c", version_name="v1", username="berta", created_at="2026-01-01T00:00:00")
        assert ChangeInfo.from_dict(change.to_dict()) == change

    def test_round_trip_no_comment_or_version_name(self):
        change = ChangeInfo(id=1, comment=None, version_name=None, username="berta", created_at="2026-01-01T00:00:00")
        assert ChangeInfo.from_dict(change.to_dict()) == change


class Test_GetAllChangesRequest:
    @pytest.mark.parametrize("named_version", [True, False])
    def test_round_trip(self, named_version):
        req = GetAllChangesRequest(op_id=1, named_version=named_version)
        assert GetAllChangesRequest.from_args_and_form(req.to_params(), {}) == req

    def test_op_id_in_the_body_of_older_clients(self):
        # msui up to 11.x sent op_id in the body and named_version in the query string
        assert GetAllChangesRequest.from_args_and_form({"named_version": "True"}, {"op_id": "1"}) == \
            GetAllChangesRequest(op_id=1, named_version=True)


class Test_GetAllChangesResponse:
    def test_round_trip(self):
        response = GetAllChangesResponse(success=True, changes=[
            ChangeInfo(id=1, comment=None, version_name=None, username="berta", created_at="2026-01-01T00:00:00"),
        ])
        assert GetAllChangesResponse.from_text(json.dumps(response.to_dict())) == response

    def test_auth_failure_sentinel(self):
        assert GetAllChangesResponse.from_text(AUTH_FAILED_TEXT) is None

    def test_round_trip_failure(self):
        response = GetAllChangesResponse(success=False, changes=[])
        assert GetAllChangesResponse.from_text(json.dumps(response.to_dict())) == response


class Test_GetChangeContentRequest:
    def test_round_trip(self):
        req = GetChangeContentRequest(ch_id=1)
        assert GetChangeContentRequest.from_args_and_form(req.to_params(), {}) == req


class Test_GetChangeContentResponse:
    def test_round_trip(self):
        response = GetChangeContentResponse(content="<xml/>")
        assert GetChangeContentResponse.from_text(json.dumps(response.to_dict())) == response

    def test_auth_failure_sentinel(self):
        assert GetChangeContentResponse.from_text(AUTH_FAILED_TEXT) is None


class Test_SetVersionNameRequest:
    def test_round_trip(self):
        req = SetVersionNameRequest(op_id=1, ch_id=2, version_name="v1")
        assert SetVersionNameRequest.from_form(req.to_form_data()) == req

    def test_none_version_name_is_omitted(self):
        req = SetVersionNameRequest(op_id=1, ch_id=2, version_name=None)
        assert "version_name" not in req.to_form_data()
        assert SetVersionNameRequest.from_form(req.to_form_data()) == req


class Test_SetVersionNameResponse:
    @pytest.mark.parametrize("success", [True, False])
    def test_round_trip(self, success):
        response = SetVersionNameResponse(success=success, message="m")
        assert SetVersionNameResponse.from_text(json.dumps(response.to_dict())) == response

    def test_auth_failure_sentinel(self):
        assert SetVersionNameResponse.from_text(AUTH_FAILED_TEXT) is None


class Test_UndoChangesRequest:
    def test_round_trip(self):
        req = UndoChangesRequest(ch_id=1)
        assert UndoChangesRequest.from_form(req.to_form_data()) == req

    def test_missing_ch_id_defaults_to_negative_one(self):
        assert UndoChangesRequest.from_form({}) == UndoChangesRequest(ch_id=-1)


class Test_UndoChangesResponse:
    @pytest.mark.parametrize("success", [True, False])
    def test_round_trip(self, success):
        response = UndoChangesResponse(success=success)
        assert UndoChangesResponse.from_text(response.to_text()) == response

    def test_wire_format_is_unchanged(self):
        assert UndoChangesResponse(success=True).to_text() == "True"
        assert UndoChangesResponse(success=False).to_text() == "False"


class Test_StatusResponse:
    def test_round_trip(self):
        response = StatusResponse(message="Mscolab server", use_saml2=True, direct_login=False)
        assert StatusResponse.from_text(json.dumps(response.to_dict())) == response

    def test_defaults_on_missing_keys(self):
        # Mirrors mscolab_connect_dialog.py's independent try/except defaults:
        # use_saml2 -> False, direct_login -> True when the key is absent.
        response = StatusResponse.from_text(json.dumps({"message": "Mscolab server"}))
        assert response.use_saml2 is False
        assert response.direct_login is True

    @pytest.mark.parametrize("text", ["not json", "[]", '"Mscolab server"', "null"])
    def test_defaults_on_invalid_json(self, text):
        response = StatusResponse.from_text(text)
        assert response == StatusResponse(message="", use_saml2=False, direct_login=True)

    @pytest.mark.parametrize("mail_enabled", [True, False])
    def test_round_trip_with_mail_enabled(self, mail_enabled):
        response = StatusResponse(message="Mscolab server", use_saml2=False, direct_login=True,
                                  mail_enabled=mail_enabled)
        assert StatusResponse.from_text(json.dumps(response.to_dict())) == response

    def test_mail_enabled_of_older_servers(self):
        # older servers don't send it, msui then offers the password reset as before
        assert StatusResponse.from_text(json.dumps({"message": "Mscolab server"})).mail_enabled is None

    def test_round_trip_with_attachment_settings(self):
        response = StatusResponse(message="Mscolab server", use_saml2=False, direct_login=True,
                                  attachment_extensions=["csv", "ftml"], max_upload_size=2 * 1024 * 1024)
        assert StatusResponse.from_text(json.dumps(response.to_dict())) == response

    def test_attachment_settings_of_older_servers(self):
        # older servers don't send them, they accept any attachment
        response = StatusResponse.from_text(json.dumps({"message": "Mscolab server"}))
        assert response.attachment_extensions is None
        assert response.max_upload_size is None
        assert "attachment_extensions" not in StatusResponse(message="", use_saml2=False, direct_login=True).to_dict()


class Test_RegisterRequest:
    def test_round_trip(self):
        req = RegisterRequest(email="berta@example.com", password="secret", username="berta", fullname="Berta Test")
        assert RegisterRequest.from_form(req.to_form_data()) == req

    def test_from_form_requires_all_fields(self):
        with pytest.raises(KeyError):
            RegisterRequest.from_form({"email": "berta@example.com"})


class Test_RegisterResponse:
    def test_round_trip_with_message(self):
        response = RegisterResponse(success=False, message="This email ID is already taken!")
        assert RegisterResponse.from_text(json.dumps(response.to_dict())) == response

    def test_round_trip_without_message(self):
        response = RegisterResponse(success=True)
        assert response.to_dict() == {"success": True}
        assert RegisterResponse.from_text(json.dumps(response.to_dict())) == response


class Test_IdpLoginAuthRequest:
    def test_round_trip(self):
        req = IdpLoginAuthRequest(token="abc")
        assert IdpLoginAuthRequest.from_json_data(req.to_json_data()) == req


class Test_IdpUserInfo:
    def test_round_trip(self):
        user = IdpUserInfo(username="berta", id=1, emailid="berta@example.com", fullname="Berta B")
        assert IdpUserInfo.from_dict(user.to_dict()) == user

    def test_older_server_without_fullname(self):
        assert IdpUserInfo.from_dict({"username": "berta", "id": 1, "emailid": "berta@example.com"}).fullname == ""

    def test_is_also_a_login_response(self):
        # msui's after_login reads the response of IDP_LOGIN_AUTH as a LoginResponse
        response = IdpLoginAuthResponse(
            success=True, token="abc", user=IdpUserInfo(username="berta", id=1, emailid="b@example.com", fullname="B"))
        login = LoginResponse.from_text(response.to_text())
        assert login.token == "abc"
        assert login.user == UserInfo(id=1, username="berta", fullname="B")


class Test_IdpLoginAuthResponse:
    def test_round_trip_success(self):
        response = IdpLoginAuthResponse(
            success=True, token="abc", user=IdpUserInfo(username="berta", id=1, emailid="berta@example.com"))
        assert IdpLoginAuthResponse.from_text(response.to_text()) == response

    def test_round_trip_failure(self):
        response = IdpLoginAuthResponse(success=False)
        assert IdpLoginAuthResponse.from_text(json.dumps(response.to_dict())) == response

    def test_to_dict_omits_token_and_user(self):
        assert IdpLoginAuthResponse(success=False).to_dict() == {"success": False}

    def test_round_trip_link_required(self):
        response = IdpLoginAuthResponse(success=False, link_required=True, emailid="berta@example.com")
        assert response.to_dict() == {"success": False, "link_required": True, "emailid": "berta@example.com"}
        assert IdpLoginAuthResponse.from_text(json.dumps(response.to_dict())) == response

    def test_round_trip_refused_with_message(self):
        response = IdpLoginAuthResponse(success=False, message="Confirm your email address")
        assert response.to_dict() == {"success": False, "message": "Confirm your email address"}
        assert IdpLoginAuthResponse.from_text(json.dumps(response.to_dict())) == response

    def test_reply_of_a_server_before_12_is_a_legacy_password(self):
        # its token is a one-time password for endpoints.TOKEN, its user has no fullname
        old = IdpLoginAuthResponse.from_text(json.dumps(
            {"success": True, "token": "password", "user": {"username": "berta", "id": 1, "emailid": "b@x.org"}}))
        assert old.legacy_password is True and old.token == "password"
        new = IdpLoginAuthResponse(success=True, token="abc", user=IdpUserInfo(username="berta", id=1,
                                                                               emailid="b@x.org"))
        assert IdpLoginAuthResponse.from_text(new.to_text()).legacy_password is False
        # the mark decides, not a missing field: a proxy or a later server may send other user fields
        unmarked = json.loads(new.to_text())
        del unmarked["login_token"]
        assert IdpLoginAuthResponse.from_text(json.dumps(unmarked)).legacy_password is True


class Test_IdpLinkRequest:
    def test_round_trip(self):
        req = IdpLinkRequest(token="token", code="code")
        assert req.to_form_data() == {"token": "token", "code": "code"}
        assert IdpLinkRequest.from_form(req.to_form_data()) == req


class Test_IdpLinkResponse:
    @pytest.mark.parametrize("success", [True, False])
    def test_round_trip(self, success):
        response = IdpLinkResponse(success=success)
        assert IdpLinkResponse.from_text(json.dumps(response.to_dict())) == response

    def test_invalid_login_token(self):
        assert IdpLinkResponse.from_text("False") == IdpLinkResponse(success=False)


class Test_ChatMessageInfo:
    def test_round_trip_without_replies(self):
        message = ChatMessageInfo(
            id=1, u_id=2, username="berta", text="hi", message_type=0, reply_id=None,
            replies=[], time="2026-01-01T00:00:00")
        assert ChatMessageInfo.from_dict(message.to_dict()) == message

    def test_round_trip_with_replies(self):
        reply = ChatMessageInfo(
            id=2, u_id=3, username="carla", text="hi back", message_type=0, reply_id=1,
            replies=[], time="2026-01-01T00:01:00")
        message = ChatMessageInfo(
            id=1, u_id=2, username="berta", text="hi", message_type=0, reply_id=None,
            replies=[reply], time="2026-01-01T00:00:00")
        assert ChatMessageInfo.from_dict(message.to_dict()) == message


class Test_GetMessagesRequest:
    def test_round_trip(self):
        req = GetMessagesRequest(op_id=1, timestamp="2026-01-01T00:00:00+00:00")
        assert GetMessagesRequest.from_args_and_form(req.to_params(), {}) == req

    def test_default_timestamp(self):
        req = GetMessagesRequest(op_id=1)
        assert req.timestamp == "1970-01-01T00:00:00+00:00"
        assert GetMessagesRequest.from_args_and_form({}, {"op_id": 1}) == req


class Test_GetMessagesResponse:
    def test_round_trip(self):
        response = GetMessagesResponse(messages=[
            ChatMessageInfo(
                id=1, u_id=2, username="berta", text="hi", message_type=0, reply_id=None,
                replies=[], time="2026-01-01T00:00:00"),
        ])
        assert GetMessagesResponse.from_text(json.dumps(response.to_dict())) == response

    def test_round_trip_empty(self):
        response = GetMessagesResponse(messages=[])
        assert GetMessagesResponse.from_text(json.dumps(response.to_dict())) == response

    def test_auth_failure_sentinel(self):
        assert GetMessagesResponse.from_text(AUTH_FAILED_TEXT) is None


class Test_MessageAttachmentRequest:
    def test_round_trip(self):
        req = MessageAttachmentRequest(op_id=1, message_type=2)
        assert MessageAttachmentRequest.from_form(req.to_form_data()) == req

    def test_missing_message_type_parses_to_none(self):
        assert MessageAttachmentRequest.from_form({"op_id": "1"}).message_type is None

    def test_op_id_is_converted_to_int(self):
        # it names the upload folder, which the attachment route only accepts as digits
        assert MessageAttachmentRequest.from_form({"op_id": "1", "message_type": "2"}).op_id == 1

    @pytest.mark.parametrize("form", [{}, {"op_id": "1.0"}, {"op_id": "1", "message_type": "x"}])
    def test_missing_or_non_integer_fields_are_invalid(self, form):
        with pytest.raises(InvalidRequest):
            MessageAttachmentRequest.from_form(form)


class Test_MessageAttachmentResponse:
    def test_round_trip_success(self):
        response = MessageAttachmentResponse(success=True, path="uploads/1/foo.png")
        assert MessageAttachmentResponse.from_text(json.dumps(response.to_dict())) == response

    def test_round_trip_failure_with_message(self):
        response = MessageAttachmentResponse(success=False, message="Could not send message. No file uploaded.")
        assert MessageAttachmentResponse.from_text(json.dumps(response.to_dict())) == response

    def test_to_dict_omits_unset_fields(self):
        assert MessageAttachmentResponse(success=True, path="p").to_dict() == {"success": True, "path": "p"}

    def test_auth_failure_sentinel(self):
        assert MessageAttachmentResponse.from_text(AUTH_FAILED_TEXT) is None


class Test_int_field:
    @pytest.mark.parametrize("value, expected", [("0", 0), ("42", 42), ("-1", -1), (7, 7), ("2147483647", 2 ** 31 - 1)])
    def test_integers(self, value, expected):
        assert int_field(value, "op_id") == expected

    @pytest.mark.parametrize("value", [
        None, "", "abc", "1.0", "1_0", " 1", "1 ", "+1", "\u0661", "\uff11", "2147483648", "100000000000000000000",
        2 ** 31, True, 1.0])
    def test_no_integers(self, value):
        with pytest.raises(InvalidRequest, match="op_id must be an integer"):
            int_field(value, "op_id")
