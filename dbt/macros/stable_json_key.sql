{% macro stable_json_key(fields) -%}
sha256(cast(json_array({{ fields | join(', ') }}) as varchar))
{%- endmacro %}
