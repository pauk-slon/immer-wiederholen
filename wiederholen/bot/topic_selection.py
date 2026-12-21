from typing import Any, NamedTuple

from wiederholen.school import Course


class StoredSelection(NamedTuple):
    topic_areas: list[str]
    topic_groups: list[str]


def get_selected_groups(state: dict[str, Any], course: Course) -> list[str]:
    # Drops ids the course no longer defines (an area or a group renamed or
    # removed in topics.yaml since the learner picked it) rather than failing
    # on them. An area includes the groups that the course adds to it later
    areas = set(state.get("topic_areas", []))
    groups = set(state.get("topic_groups", []))
    return [
        group_id
        for group_id, group in course.topic_groups.items()
        if group.area in areas or group_id in groups
    ]


def included_groups(state: dict[str, Any], course: Course) -> list[str]:
    # The groups that the exercises come from
    return get_selected_groups(state, course) or list(course.empty_selection_groups)


def get_area_groups(course: Course, area_id: str) -> list[str]:
    return [
        group_id
        for group_id, group in course.topic_groups.items()
        if group.area == area_id
    ]


def to_stored_selection(groups: list[str], course: Course) -> StoredSelection:
    # The same selection is always stored the same way, whichever buttons
    # made it. The empty selection and a whole area include the groups that
    # the course adds later
    if set(groups) == set(course.empty_selection_groups):
        return StoredSelection([], [])
    areas = [
        area_id
        for area_id in course.areas
        if set(get_area_groups(course, area_id)) <= set(groups)
    ]
    return StoredSelection(
        areas,
        [
            group_id
            for group_id in course.topic_groups
            if group_id in groups and course.topic_groups[group_id].area not in areas
        ],
    )


def restrict_to_selected_groups(course: Course, state: dict[str, Any]) -> Course:
    groups = included_groups(state, course)
    if set(groups) == set(course.topic_groups):
        return course
    return course.restricted_to(
        topic for group_id in groups for topic in course.topic_groups[group_id].topics
    )
