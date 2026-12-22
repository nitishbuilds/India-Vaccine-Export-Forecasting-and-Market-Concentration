-- Keep displayed zeros in the audit. An unreported partner has no row.
create view clean as
select period, trim(label) as country, monthly, cumulative,
       label <> 'UNSPECIFIED' as identified
from partners where period <> '2024-03';

-- Full years and the latest equal calendar windows use cumulative endpoints.
create view endpoints as
select period, total + case when period between '2022-04' and '2022-12'
    then (select total from national where period='2022-03') else 0 end as amount
from national where period <> '2024-03' and
(right(period,2)='12' or right(period,2)=(select right(max(period),2) from national));

-- A union of segment labels preserves destinations seen only before the code switch.
create view levels as
select e.period, c.country, c.identified, e.amount, round(sum(c.cumulative),2) as exports
from endpoints e join clean c on c.period=e.period or
 (e.period between '2022-04' and '2022-12' and c.period='2022-03')
group by all;

-- Break ranking ties deterministically. Never rank an unknown bucket.
create view ranked as
select *, row_number() over(partition by period order by exports desc,country) as position,
       exports/amount as share, exports/sum(exports) over(partition by period) as known_share
from levels where identified;

-- HHI uses every identified destination and renormalizes within the known subtotal.
create view concentration as
select period, sum(share) filter(position<=5) as top5, sum(share) as coverage,
       sum(power(100*known_share,2)) as hhi from ranked group by period;

-- Match endpoints one calendar year apart. Unmatched observations remain null.
create view comparison as
select a.period, b.period as prior, a.amount, b.amount as base,
       round(a.amount-b.amount,2) as delta, (a.amount-b.amount)/nullif(b.amount,0) as growth
from endpoints a join endpoints b on cast(a.period||'-01' as date)=
                                     cast(b.period||'-01' as date)+interval '1 year';

-- Use the union of both sets of names to detect one-sided records.
create view changes as
with labels as (
 select distinct c.period,c.prior,l.country from comparison c
 join levels l on l.period in (c.period,c.prior)
)
select x.period,x.country,a.exports,b.exports as previous,round(a.exports-b.exports,2) as delta,
       (a.exports-b.exports)/nullif(b.exports,0) as growth
from labels x left join levels a on (a.period,a.country)=(x.period,x.country)
left join levels b on (b.period,b.country)=(x.prior,x.country);

-- Keep signed residuals separate from country contributions.
create view residuals as
select n.period, round(n.monthly-sum(p.monthly),2) as monthly_gap,
       round(n.total-sum(p.cumulative),2) as cumulative_gap
from national n join partners p using(period) group by n.period,n.monthly,n.total;
