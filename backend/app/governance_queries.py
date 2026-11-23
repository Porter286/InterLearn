from sqlalchemy import text


APPROVALS_COMPLETE = text("""
    SELECT NOT EXISTS (
        SELECT 1 FROM proposal_scopes AS scope
        WHERE scope.proposal_id = :proposal_id
          AND NOT EXISTS (
              SELECT 1 FROM proposal_reviews AS review
              WHERE (review.proposal_id, review.course_id) = (scope.proposal_id, scope.course_id)
                AND review.decision = 'APPROVED'
          )
    )
""")

SNAPSHOT_CHANGED = text("""
    WITH snapshot AS (SELECT CAST(:snapshot AS jsonb) AS state)
    SELECT EXISTS (
        SELECT 1
        FROM snapshot, LATERAL jsonb_each_text(state -> 'topics') AS expected(id, revision)
        LEFT JOIN course_topics AS topic ON topic.id = expected.id::integer
        WHERE topic.revision IS DISTINCT FROM expected.revision::integer
        UNION ALL
        SELECT 1 FROM snapshot
        LEFT JOIN topic_relationships AS edge ON edge.id = (state #>> '{edge,id}')::integer
        WHERE state ? 'edge' AND edge.revision IS DISTINCT FROM (state #>> '{edge,revision}')::integer
        UNION ALL
        SELECT 1 FROM snapshot
        WHERE state ? 'resource'
          AND (SELECT id FROM resource_versions
               WHERE resource_id = (state #>> '{resource,id}')::integer ORDER BY version DESC LIMIT 1)
              IS DISTINCT FROM (state #>> '{resource,version_id}')::integer
    )
""")
