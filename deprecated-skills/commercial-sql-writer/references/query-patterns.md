# 商业广告 SQL 模板

模板用于快速生成结构，不代表字段一定齐全。落地前必须结合 `table-guide.md` 和 `metric-rules.md` 做字段确认和自查。

## 0. 商业大盘展点消转母版优先（2026-10 爱迪生口径）

**不要再用** `ocpx_charge_hour ∪ video_play_conv ∪ 旧电商 ROI ∪ 短剧 118` 那套 t2。仓库里 `02_整体收益_展点消转_167659`、24732 的 `170501_02/03`、25300 的 `170502_03_..._r1`、webpanel 无 `_r2` 的曝光/智能体 SQL 都是旧口径，只追溯已跑结果。

现行母版是按 `trans_type` 三分支 UNION，再按维度汇总。文档：[爱迪生 tcharge 计算口径](https://ku.baidu-int.com/knowledge/HFVrC7hq1Q/K4aC71pX9v/AUp75nm-vA/hXB8AExTk8gKzF)。相对如流 §2.1 原文：去掉 `bid_type = 3`，非电商不再排除 `trans_type` 14/78。

```text
outer group by 维度
  UNION ALL 非电商非短剧
    asp_view LEFT JOIN feed_ocpc_all_convert（浅/深转）
    trans_type NOT IN (80-88, 90, 118, 148, 159)
  UNION ALL 电商
    asp_view + ods_ocpc_all_convert
    trans_type IN (80-88, 90)
    ds_roi_tag = 90roi / 80mingtou / 80antou / NOT_ROI
  UNION ALL 短剧
    IAP 118 + IAA 148/159（1501/1833）
```

默认输出仍可只出五列；`gmv / expected_charge / cbid / ctrq / incentive` 仅在用户明确要时带上：

```sql
SUM(eshows) AS eshow,
SUM(clicks) AS click,
SUM(charge) AS charge,
SUM(tcharge) AS tcharge,
SUM(convs) AS conv
```

charge：`IF(bid_type=2 OR (bid_type=3 AND pricing_type=1), price/100000, price/100)`。CPC **不要**再写 `clk * price / 100`。

改写原则：

- 改日期、实验号、`cmatch`、`event_type`、端、维度时，patch 三分支里的过滤，不要回到旧 t2。
- 用户说“大盘”且上下文是 719 时，优先 `event_type = 'browser' AND cmatch = '719'`；需要按物料下钻时保留 `mt_id`。
- 覆盖部分：命中集合（ALS 103 等）INNER JOIN 到展点消，转化/tcharge 仍用这套三分支，不要另写孤立 SQL。
- 落地参考：`project/FEEDADS-25300 .../sql/170502_03_整体收益_..._r2.sql`（大盘）；`project/webpanel 半屏统一/sql/曝光部分展点消_..._r2.sql`（覆盖）。

骨架（日期/实验号/cmatch 自行替换；外层维度按需求改）：

```sql
SELECT
    event_day,
    exp_id,
    SUM(eshows) AS eshow,
    SUM(clicks) AS click,
    SUM(charge) AS charge,
    SUM(tcharge) AS tcharge,
    SUM(convs) AS conv
FROM (
    (
        SELECT
            t1.event_day,
            regexp_extract(ovl_exp, '(${exp_id}-[a-z0-9]+)') AS exp_id,
            SUM(eshow) AS eshows,
            SUM(clk) AS clicks,
            SUM(IF(bid_type = 2 OR (bid_type = 3 AND pricing_type = 1), price / 100000, price / 100)) AS charge,
            SUM(IF((is_hc_alter_bid = 1 AND t1.closedloop_cpa_type NOT IN ('28', '29')), deep_conv * slp_cpa_bid / 100.0, shallow_conv * ocpc_bid / 100.0)) AS tcharge,
            SUM(IF((is_hc_alter_bid = 1 AND t1.closedloop_cpa_type NOT IN ('28', '29')), deep_conv, shallow_conv)) AS convs
        FROM fc_nad.nativeads_feed_asp_view t1
        LEFT JOIN (
            SELECT
                event_day, search_id, idea_id, cmatch,
                MAX(IF(trans_type = convert_type, IF(trans_type = 20, total_num, 1), 0)) AS shallow_conv,
                MAX(IF(deep_trans_type = convert_type, total_num, 0)) AS deep_conv
            FROM fc_nad.nativeads_feed_ocpc_all_convert
            WHERE (trans_type = convert_type OR deep_trans_type = convert_type)
                AND event_day BETWEEN '${start_day}' AND '${end_day}'
                AND cmatch IN (${cmatch_list})
            GROUP BY 1, 2, 3, 4
        ) t2
            ON t1.searchid_decimal = t2.search_id
            AND t1.ideaid = t2.idea_id
            AND t1.cmatch = t2.cmatch
            AND t1.event_day = t2.event_day
        WHERE event_day BETWEEN '${start_day}' AND '${end_day}'
            AND event_type IN (${event_type_list})
            AND t1.cmatch IN (${cmatch_list})
            AND trans_type NOT IN (80, 81, 82, 83, 84, 85, 86, 87, 88, 90, 118, 148, 159)
            AND ovl_exp RLIKE '${exp_id}-(0|dz)'
        GROUP BY 1, 2
    )
    UNION ALL
    (
        -- 电商：trans_type IN (80-88, 90)，ods_ocpc_all_convert，ds_roi_tag / troi
        SELECT event_day, exp_id, SUM(eshow), SUM(clk), SUM(charge),
            SUM(IF(ds_roi_tag = 'NOT_ROI', ocpc_bid * convert_num2 / 100.0, convert_value / 100.0 / troi)),
            SUM(convert_num2)
        FROM ...
        GROUP BY 1, 2
    )
    UNION ALL
    (
        -- 短剧：trans_type IN (118, 148, 159)，IAP + IAA 1501/1833
        SELECT event_day, exp_id, SUM(eshow), SUM(clk), SUM(charge), SUM(tcharge), SUM(convs)
        FROM ...
        GROUP BY 1, 2
    )
) a
GROUP BY 1, 2
```

覆盖部分常见改法：保留三分支，只在展点消侧加命中集合。

```sql
-- 半屏 / 按钮可见等：ALS 命中 INNER JOIN asp，转化仍用上面三分支
FROM hit_pv t0
INNER JOIN asp_with_new_charge t1
    ON t0.search_id = t1.searchid_decimal
    AND t0.idea_id = t1.ideaid
LEFT JOIN new_tcharge_three_branch t2
    ON t1.searchid_decimal = t2.search_id
    AND t1.ideaid = t2.idea_id
    AND t1.event_day = t2.event_day
```

## 1. 展点消大盘

只要曝光/点击/消费、不要 tcharge 时用这段。消费请与现行大盘对齐：`price/100000` 或 `price/100`，不要用 `clk * price`。完整展点消转仍用上面的三分支。

```sql
WITH base AS (
    SELECT
        event_day,
        cmatch,
        trans_type,
        wosid,
        SUM(CAST(eshow AS BIGINT)) AS eshow,
        SUM(CAST(clk AS BIGINT)) AS click,
        SUM(
            CASE
                WHEN bid_type = '2' OR (bid_type = '3' AND pricing_type = '1')
                THEN CAST(price AS DOUBLE) / 100000
                ELSE CAST(price AS DOUBLE) / 100
            END
        ) AS charge
    FROM fc_nad.nativeads_feed_asp_view
    WHERE event_day BETWEEN '${start_day}' AND '${end_day}'
        AND event_type = '${event_type}'
        AND cmatch IN (${cmatch_list})
        -- AND wosid = '${wosid}'
    GROUP BY
        event_day,
        cmatch,
        trans_type,
        wosid
)
SELECT
    event_day,
    cmatch,
    trans_type,
    wosid,
    eshow,
    click,
    charge,
    CASE WHEN eshow > 0 THEN click / eshow ELSE 0 END AS ctr,
    CASE WHEN eshow > 0 THEN charge / eshow * 1000 ELSE 0 END AS ecpm
FROM base
ORDER BY event_day, cmatch, trans_type, wosid;
```

## 2. 带实验分组的展点消

```sql
WITH asp AS (
    SELECT
        event_day,
        CASE
            WHEN ovl_exp LIKE '%${exp_id}-0%' THEN 'exp'
            WHEN ovl_exp LIKE '%${exp_id}-dz%' THEN 'dz'
            ELSE 'other'
        END AS exp_group,
        cmatch,
        searchid_decimal,
        ideaid,
        trans_type,
        SUM(CAST(eshow AS BIGINT)) AS eshow,
        SUM(CAST(clk AS BIGINT)) AS click,
        SUM(
            CASE
                WHEN bid_type = '2' OR (bid_type = '3' AND pricing_type = '1')
                THEN CAST(price AS DOUBLE) / 100000
                ELSE CAST(price AS DOUBLE) / 100
            END
        ) AS charge
    FROM fc_nad.nativeads_feed_asp_view
    WHERE event_day BETWEEN '${start_day}' AND '${end_day}'
        AND event_type = '${event_type}'
        AND cmatch IN (${cmatch_list})
        AND (
            ovl_exp LIKE '%${exp_id}-0%'
            OR ovl_exp LIKE '%${exp_id}-dz%'
        )
    GROUP BY
        event_day,
        CASE
            WHEN ovl_exp LIKE '%${exp_id}-0%' THEN 'exp'
            WHEN ovl_exp LIKE '%${exp_id}-dz%' THEN 'dz'
            ELSE 'other'
        END,
        cmatch,
        searchid_decimal,
        ideaid,
        trans_type
)
SELECT
    event_day,
    exp_group,
    cmatch,
    trans_type,
    SUM(eshow) AS eshow,
    SUM(click) AS click,
    SUM(charge) AS charge
FROM asp
GROUP BY event_day, exp_group, cmatch, trans_type
ORDER BY event_day, exp_group, cmatch, trans_type;
```

## 3. 展点消 join 转化（非大盘、OCPX 单表简化）

大盘收益不要用这段，用上面的三分支母版。只有用户明确只要点击转化表、快速估算时才用。

```sql
WITH asp AS (
    SELECT
        event_day,
        searchid_decimal,
        ideaid,
        cmatch,
        trans_type,
        SUM(CAST(eshow AS BIGINT)) AS eshow,
        SUM(CAST(clk AS BIGINT)) AS click,
        SUM(
            CASE
                WHEN (bid_type = '3' AND pricing_type = '1') OR bid_type = '2'
                THEN CAST(price AS DOUBLE) / 1000
                ELSE CAST(clk AS DOUBLE) * CAST(price AS DOUBLE)
            END
        ) / 100 AS charge
    FROM fc_nad.nativeads_feed_asp_view
    WHERE event_day BETWEEN '${start_day}' AND '${end_day}'
        AND event_type = '${event_type}'
        AND cmatch IN (${cmatch_list})
    GROUP BY event_day, searchid_decimal, ideaid, cmatch, trans_type
),
conv AS (
    SELECT
        event_day,
        search_id,
        idea_id,
        cmatch,
        SUM(CAST(convert_num AS BIGINT)) AS conv,
        SUM(CAST(ocpc_bid AS DOUBLE) * CAST(convert_num AS DOUBLE)) / 100 AS tcharge
    FROM fc_nad.nativeads_ocpx_charge_hour
    WHERE event_day BETWEEN '${start_day}' AND '${end_day}'
        AND cmatch IN (${cmatch_list})
        AND ocpc_level = 2
        AND convert_num IS NOT NULL
        AND convert_num != '0'
    GROUP BY event_day, search_id, idea_id, cmatch
)
SELECT
    a.event_day,
    a.cmatch,
    a.trans_type,
    SUM(a.eshow) AS eshow,
    SUM(a.click) AS click,
    SUM(a.charge) AS charge,
    SUM(COALESCE(c.conv, 0)) AS conv,
    SUM(COALESCE(c.tcharge, 0)) AS tcharge
FROM asp a
LEFT JOIN conv c
    ON a.searchid_decimal = c.search_id
    AND a.ideaid = c.idea_id
    AND a.event_day = c.event_day
GROUP BY a.event_day, a.cmatch, a.trans_type
ORDER BY a.event_day, a.cmatch, a.trans_type;
```

## 4. ALS 事件命中后回看展点消

适合半屏、优惠券、私信、预渲染、按钮点击等“先找命中 PV，再看展点消”的需求。

```sql
WITH hit_pv AS (
    SELECT
        event_day,
        search_id,
        idea_id,
        cmatch,
        MAX(page) AS page,
        MAX(area) AS area
    FROM fc_nad.nativeads_ods_als_common
    WHERE event_day BETWEEN '${start_day}' AND '${end_day}'
        AND log_type IN (${log_type_list})
        -- AND page IN (${page_list})
        -- AND product_id = '${product_id}'
    GROUP BY event_day, search_id, idea_id, cmatch
),
asp AS (
    SELECT
        event_day,
        searchid_decimal,
        ideaid,
        cmatch,
        SUM(CAST(eshow AS BIGINT)) AS eshow,
        SUM(CAST(clk AS BIGINT)) AS click,
        SUM(
            CASE
                WHEN (bid_type = '3' AND pricing_type = '1') OR bid_type = '2'
                THEN CAST(price AS DOUBLE) / 1000
                ELSE CAST(clk AS DOUBLE) * CAST(price AS DOUBLE)
            END
        ) / 100 AS charge
    FROM fc_nad.nativeads_feed_asp_view
    WHERE event_day BETWEEN '${start_day}' AND '${end_day}'
        AND event_type = '${event_type}'
        AND cmatch IN (${cmatch_list})
    GROUP BY event_day, searchid_decimal, ideaid, cmatch
)
SELECT
    h.event_day,
    h.cmatch,
    h.page,
    h.area,
    SUM(a.eshow) AS eshow,
    SUM(a.click) AS click,
    SUM(a.charge) AS charge
FROM hit_pv h
LEFT JOIN asp a
    ON h.search_id = a.searchid_decimal
    AND h.idea_id = a.ideaid
    AND h.event_day = a.event_day
GROUP BY h.event_day, h.cmatch, h.page, h.area
ORDER BY h.event_day, h.cmatch, h.page, h.area;
```

## 5. 按 search_id / idea_id 下钻

```sql
SELECT
    event_day,
    searchid_decimal,
    ideaid,
    cmatch,
    trans_type,
    wosid,
    mt_id,
    place_id,
    ovl_exp,
    CAST(eshow AS BIGINT) AS eshow,
    CAST(clk AS BIGINT) AS click,
    CASE
        WHEN (bid_type = '3' AND pricing_type = '1') OR bid_type = '2'
        THEN CAST(price AS DOUBLE) / 1000 / 100
        ELSE CAST(clk AS DOUBLE) * CAST(price AS DOUBLE) / 100
    END AS charge
FROM fc_nad.nativeads_feed_asp_view
WHERE event_day BETWEEN '${start_day}' AND '${end_day}'
    AND event_type = '${event_type}'
    AND searchid_decimal IN (${search_id_list})
ORDER BY event_day, searchid_decimal, ideaid;
```

下钻 SQL 不要过早聚合；优先保留能解释问题的字段。
