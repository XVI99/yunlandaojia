package com.jzo2o.foundations.service;
import com.jzo2o.common.expcetions.BadRequestException;
import com.jzo2o.common.model.PageResult;
import com.jzo2o.foundations.model.dto.response.ServeAggregationSimpleResDTO;
import com.jzo2o.foundations.constants.IndexConstants;
import com.jzo2o.common.utils.JsonUtils;
import org.elasticsearch.client.*;
import org.elasticsearch.action.search.*;
import org.elasticsearch.index.query.*;
import org.elasticsearch.search.sort.SortOrder;
import org.springframework.stereotype.Service;
import java.io.IOException;
import java.util.*;
import java.util.stream.Collectors;
@Service
public class ServeSearchService {
 private final RestHighLevelClient client;
 public ServeSearchService(RestHighLevelClient client){this.client=client;}
 public PageResult<ServeAggregationSimpleResDTO> search(String city,String keyword,Long type,int page,int size){
  if(city==null||city.isBlank())throw new BadRequestException("城市编码不能为空");
  if(page<1||size<1||size>100||(long)page*size>10000)throw new BadRequestException("分页参数不合法");
  BoolQueryBuilder query=QueryBuilders.boolQuery().filter(QueryBuilders.termQuery("city_code",city));
  if(type!=null)query.filter(QueryBuilders.termQuery("serve_type_id",type));
  if(keyword!=null&&!keyword.isBlank())query.must(QueryBuilders.multiMatchQuery(keyword,"serve_item_name","serve_type_name"));
  SearchRequest request=new SearchRequest(IndexConstants.SERVE);
  request.source().query(query).sort("serve_item_sort_num",SortOrder.ASC).sort("id",SortOrder.ASC).from((page-1)*size).size(size).trackTotalHits(true);
  try{
   SearchResponse response=client.search(request,RequestOptions.DEFAULT);
   List<ServeAggregationSimpleResDTO> list=Arrays.stream(response.getHits().getHits()).map(hit->JsonUtils.toBean(hit.getSourceAsString(),ServeAggregationSimpleResDTO.class)).collect(Collectors.toList());
   return PageResult.of(list,size,(long)page,response.getHits().getTotalHits().value);
  }catch(IOException e){throw new IllegalStateException("搜索服务暂时不可用",e);}
 }
}
