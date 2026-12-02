package com.jzo2o.orders.core;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.time.*;
import java.util.*;
import java.util.zip.*;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;

/** Local order statistics, including independently verified TiDB archives. Amounts are simulator amounts. */
@org.springframework.boot.autoconfigure.condition.ConditionalOnProperty(name="app.runtime-role",havingValue="fulfillment",matchIfMissing=true)
@RestController
@RequestMapping("/orders-history/operation/orders-statistics")
public class StatisticsController {
    private final JdbcTemplate db;private final OrderArchive archive;private final BusinessService business;
    StatisticsController(JdbcTemplate db,OrderArchive archive,BusinessService business){this.db=db;this.archive=archive;this.business=business;}
    Map<String,Object> summarize(Map<String,String> query){
        ZoneId zone=ZoneId.of("Asia/Shanghai");LocalDate to=LocalDate.parse(query.getOrDefault("maxTime",LocalDate.now(zone).toString()).substring(0,10)),from=LocalDate.parse(query.getOrDefault("minTime",to.minusDays(30).toString()).substring(0,10));
        BusinessService.require(!to.isBefore(from)&&!from.plusDays(366).isBefore(to),"statistics range must be within 366 days");
        Map<String,Map<String,Object>> unique=new LinkedHashMap<>();for(Map<String,Object> row:db.queryForList("SELECT * FROM f_orders"))unique.put(row.get("id").toString(),row);for(Map<String,Object> row:archive.list(0,4))unique.put(row.get("id").toString(),row);
        long total=0,effective=0,cancel=0,closed=0,amount=0,paid=0;Map<LocalDate,Long> trend=new TreeMap<>();for(LocalDate day=from;!day.isAfter(to);day=day.plusDays(1))trend.put(day,0L);
        for(Map<String,Object> row:unique.values()){
            LocalDate day=BusinessService.instant(row.get("created_at")).atZone(zone).toLocalDate();if(day.isBefore(from)||day.isAfter(to))continue;
            total++;trend.put(day,trend.get(day)+1);String status=row.get("status").toString();
            if("COMPLETED".equals(status)){effective++;Map<String,Object>d=business.details(row.get("id").toString());amount+=BusinessService.number(d.getOrDefault("payable_cents",row.get("total_cents")));}
            if(Set.of("CANCELLED","REFUNDING","REFUNDED").contains(status))cancel++;
        }
        closed=db.queryForObject("SELECT COUNT(*) FROM f_cancellations WHERE reason='支付超时自动取消' AND created_at>=? AND created_at<?",Long.class,from.toString(),to.plusDays(1).toString());
        List<Map<String,Object>> values=new ArrayList<>();trend.forEach((day,n)->values.add(Map.of("dateTime",day.toString(),"count",n)));
        Map<String,Object> result=new LinkedHashMap<>();result.put("totalOrderNum",total);result.put("effectiveOrderNum",effective);result.put("cancelOrderNum",Math.max(0,cancel-closed));result.put("closeOrderNum",closed);result.put("effectiveOrderTotalAmount",BusinessService.money(amount));result.put("realPayAveragePrice",effective==0?0:BusinessService.money(amount).divide(java.math.BigDecimal.valueOf(effective),2,java.math.RoundingMode.HALF_UP));result.put("ordersTrend",values);result.put("paymentMode","SIMULATOR");result.put("minTime",from.toString());result.put("maxTime",to.toString());return result;
    }
    @GetMapping("/homePage") public Object page(@RequestParam Map<String,String> query){return CourseController.ok(summarize(query));}
    static void entry(ZipOutputStream zip,String name,String data)throws IOException{zip.putNextEntry(new ZipEntry(name));zip.write(data.getBytes(StandardCharsets.UTF_8));zip.closeEntry();}
    static String escape(Object value){return String.valueOf(value).replace("&","&amp;").replace("<","&lt;").replace(">","&gt;").replace("\"","&quot;");}
    @GetMapping("/downloadStatistics") public ResponseEntity<byte[]> download(@RequestParam Map<String,String> query)throws IOException{
        Map<String,Object> stats=summarize(query);StringBuilder rows=new StringBuilder();int i=1;
        for(Map.Entry<String,Object> item:stats.entrySet())if(!item.getKey().equals("ordersTrend")){rows.append("<row r=\"").append(i).append("\"><c t=\"inlineStr\"><is><t>").append(escape(item.getKey())).append("</t></is></c><c t=\"inlineStr\"><is><t>").append(escape(item.getValue())).append("</t></is></c></row>");i++;}
        ByteArrayOutputStream bytes=new ByteArrayOutputStream();try(ZipOutputStream zip=new ZipOutputStream(bytes)){
            entry(zip,"[Content_Types].xml","<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\"><Default Extension=\"rels\" ContentType=\"application/vnd.openxmlformats-package.relationships+xml\"/><Default Extension=\"xml\" ContentType=\"application/xml\"/><Override PartName=\"/xl/workbook.xml\" ContentType=\"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml\"/><Override PartName=\"/xl/worksheets/sheet1.xml\" ContentType=\"application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml\"/></Types>");
            entry(zip,"_rels/.rels","<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\"><Relationship Id=\"rId1\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument\" Target=\"xl/workbook.xml\"/></Relationships>");
            entry(zip,"xl/workbook.xml","<workbook xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\" xmlns:r=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships\"><sheets><sheet name=\"订单统计\" sheetId=\"1\" r:id=\"rId1\"/></sheets></workbook>");
            entry(zip,"xl/_rels/workbook.xml.rels","<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\"><Relationship Id=\"rId1\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet\" Target=\"worksheets/sheet1.xml\"/></Relationships>");
            entry(zip,"xl/worksheets/sheet1.xml","<worksheet xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\"><sheetData>"+rows+"</sheetData></worksheet>");
        }
        return ResponseEntity.ok().contentType(MediaType.parseMediaType("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")).header("Content-Disposition","attachment; filename*=utf-8''orders-statistics.xlsx").body(bytes.toByteArray());
    }
}
